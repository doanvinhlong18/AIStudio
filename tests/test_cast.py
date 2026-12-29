import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.assets import catalog, seed, validate_character
from studio.cast import adopt_sticker_cast
from studio.db import Database
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    ArtworkRequest,
    CharacterDefinition,
    EpisodeSpec,
    PartRef,
    Script,
    ScriptScene,
    Status,
    STICKER_STYLE,
)


def test_fresh_studio_uses_only_independent_sticker_characters(config):
    app = create_app(config)
    client, db = TestClient(app), app.state.db
    characters = client.get("/api/characters").json()
    assert (Path(__file__).resolve().parents[1] / "output/imagegen/cast-neutral-v1/manifest.json").is_file()
    expected_ids = {"binh", "male-01", "male-02", "male-03", "female-01", "female-02"}
    assert {c["id"] for c in characters} == expected_ids
    char = CharacterDefinition.model_validate(next(c for c in characters if c["id"] == "binh"))
    assert char.render_mode == "sprite" and not any((char.body, char.hair, char.outfit))
    validate_character(db, char)
    parts = client.get("/api/library/parts").json()
    assert {p["kind"] for p in parts} == {"sprite", "background"}
    assert len(parts) == len(expected_ids) + 2 and not any(p["approved"] for p in parts)
    assert sum("male" in p["tags"] for p in parts) == 3
    assert sum("female" in p["tags"] for p in parts) == 2
    assert client.get("/api/characters/binh/1/preview").headers["content-type"] == "image/png"
    assert client.get("/api/series").json()["style"] == STICKER_STYLE
    before = db.list("characters", all_versions=True), db.list("parts", all_versions=True)
    seed(db)
    assert before == (db.list("characters", all_versions=True), db.list("parts", all_versions=True))


def test_migration_retires_old_cast_and_preserves_history(config, db):
    # Store a historical episode; archive policy must not rewrite its exact refs or video.
    ep = EpisodeSpec(
        id="historical",
        idea="Câu chuyện đã xuất",
        created_at=time.time(),
        status=Status.APPROVED,
        script_approved=True,
        assets_approved=True,
        video_approved=True,
        art=ArtPlan(
            scenes=[
                ArtScene(
                    id="s0", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))]
                )
            ]
        ),
        artifacts={"video": "artifacts/historical.mp4"},
    )
    video = config.data_dir / "artifacts/historical.mp4"
    video.write_bytes(b"historical-video")
    db.save_episode(ep)
    with db.connect() as c:
        old = {
            tuple(row[:3]): row[3]
            for row in c.execute(
                "SELECT collection,id,version,body FROM documents WHERE collection!='series'"
            )
        }
    result = adopt_sticker_cast(db)
    assert result["mode"] == "sprite"
    assert [c["id"] for c in db.active_library("characters")] == ["binh"]
    assert db.active_library("characters")[0]["render_mode"] == "sprite"
    assert not any(p["kind"] in {"body", "hair", "outfit", "expression"} for p in db.active_library("parts"))
    assert db.episode(ep.id) == ep and video.read_bytes() == b"historical-video"
    with db.connect() as c:
        for key, body in old.items():
            assert (
                c.execute(
                    "SELECT body FROM documents WHERE collection=? AND id=? AND version=?", key
                ).fetchone()[0]
                == body
            )
    assert adopt_sticker_cast(db) == result
    seed(db)
    assert len(db.active_library("characters")) == 1
    assert all(c["id"] != "an" for c in catalog(db)["characters"])
    client = TestClient(create_app(config))
    assert client.post("/api/characters/an/1/approve").status_code == 400
    assert client.post("/api/library/parts/hair-1/1/approve").status_code == 400
    assert client.post("/api/characters", json=db.get("characters", "an", 1)).status_code == 400
    client.post("/api/library/approve-seed")
    assert not any(c["id"] == "an" for c in client.get("/api/characters").json())


@pytest.mark.asyncio
async def test_sprite_cast_blocks_svg_fallback_and_uses_base_reference(config):
    app = create_app(config)
    client, db, pipeline = TestClient(app), app.state.db, app.state.pipeline
    client.post("/api/library/approve-seed")
    char = CharacterDefinition.model_validate(db.active_library("characters")[0])
    ep = EpisodeSpec(
        id="sticker-test",
        idea="Bình chào mọi người",
        created_at=time.time(),
        script=Script(
            title="Xin chào",
            description="",
            hashtags=[],
            scenes=[ScriptScene(id="s0", narration="Xin chào.", visual="Bình đứng nghỉ")],
        ),
        art=ArtPlan(
            scenes=[
                ArtScene(
                    id="s0",
                    background=PartRef(id="painted-room"),
                    actors=[Actor(character=PartRef(id=char.id, version=char.version))],
                )
            ]
        ),
    )
    parts, _ = pipeline.resolve_assets(ep, approved=True)
    assert ep.art.scenes[0].actors[0].sprite == char.base_sprite
    assert all(p["kind"] not in {"body", "hair", "outfit", "expression"} for p in parts)
    ep.art.scenes[0].actors[0].motion = "walk"
    with pytest.raises(ValueError, match="khớp"):
        pipeline.resolve_assets(ep, approved=True)
    config.router_key = "test-key"
    request = ArtworkRequest(
        request_key="sticker-reference-001",
        asset_id="next-pose",
        name="Tư thế tiếp theo",
        kind="sprite",
        prompt="Bình gật đầu nhẹ nhàng",
        sprite={"character": {"id": char.id, "version": char.version}},
    )
    app.state.artwork.status = lambda: {"installed": True}
    job = app.state.artwork.enqueue(request)
    assert job.request.reference == char.base_sprite
    # The default seed does not silently approve artwork on a new installation.
    fresh = Database(config.data_dir / "fresh.sqlite3")
    seed(fresh)
    assert not fresh.get("series", "main")["artwork_approved"]


def test_retry_historical_draft_replans_visuals_without_rewriting_script(config, db):
    from studio.pipeline import Pipeline

    script = Script(
        title="Bản cũ",
        description="",
        hashtags=[],
        scenes=[ScriptScene(id="s0", narration="Một câu chuyện nhỏ.", visual="An ở trong phòng")],
    )
    ep = EpisodeSpec(
        id="old-draft",
        idea="Một câu chuyện nhỏ",
        created_at=time.time(),
        status=Status.ATTENTION,
        checkpoint="render_ready",
        script=script,
        script_approved=True,
        assets_approved=True,
        art=ArtPlan(
            scenes=[
                ArtScene(
                    id="s0", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))]
                )
            ]
        ),
    )
    db.save_episode(ep)
    adopt_sticker_cast(db)
    series = db.get("series", "main")
    series.update(voice_approved=True, artwork_approved=True)
    db.put("series", series)
    new = Pipeline(config, db, None, None).action(ep.id, "retry")
    assert new.script == script and new.script_approved
    assert new.revision == 2 and new.checkpoint == "script_ready" and new.art is None
    assert not new.assets_approved and not new.video_approved
    assert db.jobs()[0]["stage"] == "art"
