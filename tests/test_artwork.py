import base64
import hashlib
import io
import json
import time
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from studio.api import create_app
from studio.artwork import Artwork, png_bytes, write_atomic
from studio.assets import store_part
from studio.db import Conflict
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    ArtworkRequest,
    AssetPart,
    EpisodeSpec,
    PartRef,
    ProductionPlan,
    ProductionScene,
    SceneEdit,
    Script,
    ScriptScene,
    Status,
)
from studio.pipeline import Pipeline
from studio.runtime import CodexRuntime


def picture(color="#ff00ff"):
    out = io.BytesIO()
    image = Image.new("RGB", (180, 240), color)
    ImageDraw.Draw(image).ellipse((40, 20, 140, 220), fill="#ddbb77")
    image.save(out, format="PNG")
    return out.getvalue()


def brief(**kwargs):
    return ArtworkRequest(
        request_key="test-request-001",
        asset_id="test-art",
        name="Ảnh mẫu",
        kind="background",
        prompt="Bối cảnh phòng khách ấm áp",
        **kwargs,
    )


@pytest.mark.asyncio
async def test_import_idempotency_versions_and_approval(config):
    app = create_app(config)
    client, art = TestClient(app), app.state.artwork
    data = {**brief().model_dump(), "image_base64": base64.b64encode(picture()).decode()}
    first = client.post("/api/artwork/import", json=data)
    assert first.status_code == 200
    assert client.post("/api/artwork/import", json=data).json()["id"] == first.json()["id"]
    changed = {**data, "name": "Nội dung khác"}
    assert client.post("/api/artwork/import", json=changed).status_code == 409
    claimed = art.claim("test")
    part = await art.execute(claimed, "test")
    assert not part.approved and art.get(claimed.id).state == "completed"
    assert client.get(f"/api/library/parts/{part.id}/1/preview").headers["content-type"] == "image/png"
    assert client.get(f"/api/files/{part.image.path}").status_code == 200
    assert client.get("/api/files/library/../studio.sqlite3").status_code == 404
    assert client.get(f"/api/artwork/jobs/{claimed.id}/provenance").status_code == 200
    client.post(f"/api/library/parts/{part.id}/1/approve")
    data["request_key"] = "test-request-002"
    client.post("/api/artwork/import", json=data)
    next_part = await art.execute(art.claim("test"), "test")
    assert next_part.version == 2 and not next_part.approved
    assert app.state.db.get("parts", part.id, 1)["approved"]
    assert next_part.image.sha256 == part.image.sha256
    altered = part.model_copy(update={"name": "Changed"})
    with pytest.raises(Conflict):
        store_part(app.state.db, altered)


@pytest.mark.asyncio
async def test_restart_reuses_saved_image_and_never_replays_unknown_generation(config, db, monkeypatch):
    config.router_key = "test-only-key"
    art = Artwork(config, db, CodexRuntime(config, db))
    job = art.enqueue(brief())
    art.claim("old")
    with db.connect() as c:
        c.execute("UPDATE artwork_jobs SET lease_until=0")
    assert art.claim("new") is None
    assert art.get(job.id).state == "failed" and "quota" in art.get(job.id).error
    art.retry(job.id)
    art.claim("old")
    write_atomic(art.folder(job.id) / "original.png", png_bytes(picture()))
    with db.connect() as c:
        c.execute("UPDATE artwork_jobs SET lease_until=0")
    recovered = art.claim("new")

    async def unexpected(*args):
        pytest.fail("Saved image must not call any model again")

    monkeypatch.setattr(art, "generate", unexpected)
    part = await art.execute(recovered, "new")
    assert part.version == 1
    with pytest.raises(Conflict):
        await art.execute(recovered, "old")
    assert len([p for p in db.list("parts", all_versions=True) if p["id"] == part.id]) == 1


@pytest.mark.asyncio
async def test_sprite_cutout_and_binding_gate(config, db, monkeypatch):
    art = Artwork(config, db, CodexRuntime(config, db))
    monkeypatch.setattr(art, "status", lambda: {"installed": True})
    req = ArtworkRequest(
        request_key="test-sprite-001",
        asset_id="an-happy",
        name="An vui",
        kind="sprite",
        prompt="An vẫy tay, nét viền kem",
        sprite={"character": {"id": "an"}, "expression": "happy", "motion": "wave"},
    )

    async def cutout(args, **kwargs):
        assert "STUDIO_ROUTER_KEY" not in kwargs["env"] and "OPENAI_API_KEY" not in kwargs["env"]
        image = Image.new("RGBA", (180, 240))
        ImageDraw.Draw(image).ellipse((40, 20, 140, 220), fill="#ddbb77")
        image.save(args[args.index("--out") + 1])

    monkeypatch.setattr("studio.artwork.run_process", cutout)
    art.enqueue(req, imported=picture())
    part = await art.execute(art.claim("test"), "test")
    assert part.image.width == part.image.height == 1000
    assert part.anchor == (500, 950)
    for collection in ("parts", "characters"):
        for value in db.list(collection):
            if value["id"] != part.id:
                value["approved"] = True
                db.put(collection, value, value["version"])
    ep = EpisodeSpec(
        id="sprite-episode",
        idea="Bản kiểm thử sprite",
        created_at=time.time(),
        checkpoint="production_ready",
        script_approved=True,
        assets_approved=True,
        script=Script(
            title="Mẫu",
            description="",
            hashtags=[],
            scenes=[ScriptScene(id="s0", narration="Xin chào.", visual="An vẫy tay")],
        ),
        art=ArtPlan(
            scenes=[
                ArtScene(
                    id="s0", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))]
                )
            ]
        ),
        production=ProductionPlan(scenes=[ProductionScene(id="s0", camera="static", transition="cut")]),
    )
    db.save_episode(ep)
    pipeline = Pipeline(config, db, None, None)
    ep = pipeline.edit_scene(ep.id, "s0", SceneEdit(sprite=PartRef(id=part.id)))
    assert ep.status == Status.ASSET_REVIEW and not ep.assets_approved
    assert ep.art.scenes[0].actors[0].expression == "happy"
    with pytest.raises(ValueError, match="khớp"):
        pipeline.edit_scene(ep.id, "s0", SceneEdit(expression="angry"))
    part.approved = True
    db.put("parts", part, 1)
    pipeline.action(ep.id, "approve_assets")
    # A scene's snapshot retains the exact selected version.
    assert db.episode(ep.id).art.scenes[0].actors[0].sprite.version == 1
    pipeline.action(ep.id, "pause")
    cleared = pipeline.edit_scene(ep.id, "s0", SceneEdit(sprite=None))
    assert cleared.art.scenes[0].actors[0].sprite is None
    cleared.script_approved = False
    db.save_episode(cleared)
    with pytest.raises(ValueError, match="kịch bản"):
        pipeline.edit_scene(ep.id, "s0", SceneEdit(background=PartRef(id="bg-room")))
    with pytest.raises(ValueError, match="kịch bản"):
        await pipeline.execute(
            SimpleNamespace(episode_id=cleared.id, revision=cleared.revision, stage="render")
        )


def test_reject_invalid_images_metadata_and_external_reference(config, db):
    with pytest.raises(ValueError):
        png_bytes(b"<svg><script>unsafe</script></svg>")
    with pytest.raises(ValueError):
        AssetPart(
            id="bad",
            name="Bad",
            kind="background",
            image={"path": "../../secret.png", "sha256": "0" * 64, "width": 1, "height": 1},
        )
    art = Artwork(config, db, CodexRuntime(config, db))
    with pytest.raises(ValueError, match="tham chiếu"):
        art.enqueue(brief(reference=PartRef(id="bg-room")), imported=picture())
    assert (
        hashlib.sha256(png_bytes(picture())).hexdigest() == hashlib.sha256(png_bytes(picture())).hexdigest()
    )


@pytest.mark.asyncio
async def test_router_auth_binary_json_and_no_external_url_fallback(config, db, monkeypatch):
    config.router_key = "test-only-router-key"
    art = Artwork(config, db, CodexRuntime(config, db))
    response_body = {"data": [{"b64_json": base64.b64encode(picture()).decode()}]}
    expect_reference = False

    def transport(request):
        assert request.url.host == "127.0.0.1"
        assert request.url.path == "/v1/images/generations"
        assert request.headers["authorization"] == "Bearer test-only-router-key"
        if expect_reference:
            body = json.loads(request.content)
            assert body["image"].startswith("data:image/png;base64,")
            assert body["size"] == "auto"
        return httpx.Response(200, json=response_body)

    client = httpx.AsyncClient
    monkeypatch.setattr(
        "studio.artwork.httpx.AsyncClient",
        lambda **kwargs: client(**kwargs, transport=httpx.MockTransport(transport)),
    )
    job = art.enqueue(brief())
    assert png_bytes(await art.generate(job, "cx/gpt-image-2", "sticker"))
    part = await art.execute(art.claim("test"), "test")
    reference_request = brief().model_copy(
        update={"request_key": "test-reference-001", "reference": PartRef(id=part.id, version=part.version)}
    )
    reference_job = art.enqueue(reference_request)
    expect_reference = True
    assert png_bytes(await art.generate(reference_job, "cx/gpt-image-2", "sticker"))
    expect_reference = False
    response_body = {"data": [{"url": "https://untrusted.example/image.png"}]}
    with pytest.raises(ValueError, match="URL"):
        await art.generate(job, "cx/gpt-image-2", "sticker")
