import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from studio.api import create_app
from studio.assets import seed_legacy
from studio.db import Conflict
from studio.media import Media
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    AudioSegment,
    EpisodeSpec,
    PartRef,
    ProductionPlan,
    ProductionScene,
    SceneApproval,
    SceneEdit,
    Script,
    ScriptScene,
    Series,
    Status,
)
from studio.pipeline import Pipeline
from studio.planning import plan_schema


def fixture_episode(config, db):
    # Approvals below belong only to isolated legacy fixtures, never production data.
    for collection in ("parts", "characters"):
        for value in db.list(collection):
            value["approved"] = True
            db.put(collection, value, value["version"])
    ids = ["first", "second"]
    ep = EpisodeSpec(
        id="scene-fixture",
        idea="Isolated scene review fixture",
        created_at=0,
        review_scenes=True,
        status=Status.RUNNING,
        checkpoint="production_ready",
        script_approved=True,
        assets_approved=True,
        duration=60,
        script=Script(
            title="Fixture",
            description="",
            hashtags=[],
            scenes=[ScriptScene(id=id, narration="Lời kiểm thử.", visual="Cảnh kiểm thử") for id in ids],
        ),
        art=ArtPlan(
            scenes=[
                ArtScene(id=id, background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))])
                for id in ids
            ]
        ),
        production=ProductionPlan(
            scenes=[ProductionScene(id=id, camera="static", transition="cut") for id in ids]
        ),
        audio={
            id: [AudioSegment(text="Lời kiểm thử.", path="artifacts/fixture.wav", duration=30, cache_key=id)]
            for id in ids
        },
    )
    db.save_episode(ep)
    return ep


@pytest.fixture
def process(monkeypatch):
    calls = []

    async def fake_process(args, **kwargs):
        calls.append(args)
        output = args[3] if args[0] == "node" else args[-1]
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(f"isolated mock media {len(calls)}".encode())
        return ""

    monkeypatch.setattr("studio.media.run_process", fake_process)
    return calls


def video_calls(calls):
    return [args for args in calls if args[0] == "node" and "video" in args]


def test_facing_edit_preserves_speech_and_invalidates_only_affected_review(config, db):
    ep = fixture_episode(config, db)
    ep.status = Status.PAUSED
    ep.art.scenes[0].actors.append(Actor(character=PartRef(id="binh"), x=0.75))
    ep.art.scenes[0].actors[0].look_at = "binh"
    db.save_episode(ep)
    before_audio, before_voice = ep.audio.copy(), ep.voice_cast.copy()
    second = ep.art.scenes[1].model_dump()
    pipeline = Pipeline(config, db, None, None)
    edited = pipeline.edit_scene(
        ep.id, "first", SceneEdit(facing="left", look_at=None, positions=[{"at": 0.4, "x": 0.4}])
    )
    assert edited.art.scenes[0].actors[0].look_at is None
    assert edited.art.scenes[0].actors[0].facing == "left"
    assert edited.audio == before_audio and edited.voice_cast == before_voice
    assert edited.art.scenes[1].model_dump() == second
    assert edited.revision == ep.revision + 1 and not edited.video_approved


async def render_fixture(config, db):
    ep = fixture_episode(config, db)
    pipeline = Pipeline(config, db, None, Media(config, db))
    return pipeline, await pipeline.execute(
        SimpleNamespace(stage="render", episode_id=ep.id, revision=ep.revision)
    )


def approve_all(pipeline, ep):
    for id in ("first", "second"):
        ep = pipeline.approve_scene(
            ep.id,
            id,
            SceneApproval(expected_revision=ep.revision, source_key=ep.scene_previews[id].source_key),
        )
    return ep


def test_new_episode_defaults_to_scene_review_but_old_episode_keeps_automatic_assembly(config, db):
    pipeline = Pipeline(config, db, None, Media(config, db))
    assert Series().review_scenes
    assert pipeline.create("Một tập mới để duyệt cảnh").review_scenes
    assert not EpisodeSpec(id="old", idea="Bản cũ", created_at=0).review_scenes
    ids = [f"scene-{i}" for i in range(90)]
    script = Script(
        title="Long fixture",
        description="",
        hashtags=[],
        scenes=[ScriptScene(id=id, narration="Lời kể.", visual="Cảnh") for id in ids],
    )
    assert len(script.scenes) == 90
    assert plan_schema(ProductionPlan, ids).model_json_schema()["properties"]["scenes"]["maxItems"] == 90


@pytest.mark.asyncio
async def test_render_stops_at_clips_and_only_explicit_approved_assembly_concatenates(config, db, process):
    pipeline, ep = await render_fixture(config, db)
    assert ep.status == Status.SCENE_REVIEW and ep.checkpoint == "scenes_ready"
    assert len(video_calls(process)) == 2 and not any(args[0] == "ffmpeg" for args in process)
    assert not ep.artifacts and not any(p.approved for p in ep.scene_previews.values())
    with pytest.raises(ValueError, match="duyệt"):
        pipeline.action(ep.id, "assemble", expected_revision=ep.revision)
    first = ep.scene_previews["first"]
    with pytest.raises(Conflict):
        pipeline.approve_scene(
            ep.id, "first", SceneApproval(expected_revision=ep.revision + 1, source_key=first.source_key)
        )
    with pytest.raises(Conflict):
        pipeline.approve_scene(
            ep.id, "first", SceneApproval(expected_revision=ep.revision, source_key="0" * 64)
        )
    ep = approve_all(pipeline, ep)
    assert ep.status == Status.SCENE_REVIEW  # Approving the last scene does not assemble.
    ep = pipeline.action(ep.id, "assemble", expected_revision=ep.revision)
    assert pipeline.next_stage(ep) == "assemble" and ep.status == Status.RUNNING
    ep = await pipeline.execute(SimpleNamespace(stage="assemble", episode_id=ep.id, revision=ep.revision))
    assert ep.checkpoint == "render_ready" and pipeline.next_stage(ep) == "qa"
    assert not ep.video_approved and len(video_calls(process)) == 2
    manifest = (config.data_dir / ep.artifacts["video"]).with_name("concat.txt").read_text(encoding="utf-8")
    assert manifest.index(ep.scene_previews["first"].path) < manifest.index(ep.scene_previews["second"].path)


@pytest.mark.asyncio
async def test_rerender_only_selected_clip_preserves_other_approval_and_old_file(config, db, process):
    pipeline, ep = await render_fixture(config, db)
    ep = approve_all(pipeline, ep)
    old_first = ep.scene_previews["first"].model_copy()
    old_second = ep.scene_previews["second"].model_copy()
    ep = pipeline.rerender_scene(ep.id, "first", ep.revision)
    assert ep.status == Status.RUNNING and "first" not in ep.scene_previews
    with pytest.raises(Conflict):
        pipeline.approve_scene(
            ep.id, "second", SceneApproval(expected_revision=ep.revision, source_key=old_second.source_key)
        )
    ep = await pipeline.execute(SimpleNamespace(stage="scene_render", episode_id=ep.id, revision=ep.revision))
    assert len(video_calls(process)) == 3
    assert ep.scene_previews["first"].path != old_first.path
    assert (config.data_dir / old_first.path).is_file()
    assert not ep.scene_previews["first"].approved
    assert ep.scene_previews["second"] == old_second
    assert not ep.artifacts and not ep.video_approved
    restarted = await pipeline.execute(
        SimpleNamespace(stage="scene_render", episode_id=ep.id, revision=ep.revision)
    )
    assert restarted.status == Status.SCENE_REVIEW and len(video_calls(process)) == 3


@pytest.mark.asyncio
async def test_changed_clip_or_timeline_cannot_reuse_approval(config, db, process):
    pipeline, ep = await render_fixture(config, db)
    ep = approve_all(pipeline, ep)
    (config.data_dir / ep.scene_previews["first"].path).write_bytes(b"changed after review")
    with pytest.raises(Conflict, match="File cảnh"):
        pipeline.action(ep.id, "assemble", expected_revision=ep.revision)
    assert not any(args[0] == "ffmpeg" for args in process)
    edited = pipeline.edit_scene(ep.id, "first", SceneEdit(narration="Lời kể mới cần duyệt lại."))
    assert "first" not in edited.scene_previews and edited.scene_previews["second"].approved
    assert not edited.script_approved and edited.timeline is None


@pytest.mark.asyncio
async def test_forced_scene_restart_reuses_completed_receipt_without_overwriting(config, db, process):
    pipeline, ep = await render_fixture(config, db)
    media = pipeline.media
    first = await media.render_scenes(
        ep.timeline, ep.id, 10, scene_ids=["first"], refresh_scene_ids=["first"]
    )
    again = await media.render_scenes(
        ep.timeline, ep.id, 10, scene_ids=["first"], refresh_scene_ids=["first"]
    )
    assert first == again and len(video_calls(process)) == 3
    newer = await media.render_scenes(
        ep.timeline, ep.id, 11, scene_ids=["first"], refresh_scene_ids=["first"]
    )
    assert newer[0].path != first[0].path and len(video_calls(process)) == 4


@pytest.mark.asyncio
async def test_partial_render_is_saved_and_recovery_reuses_finished_clip(config, db, monkeypatch):
    ep = fixture_episode(config, db)
    calls = []
    failed = False

    async def interrupted(args, **kwargs):
        nonlocal failed
        calls.append(args[-1])
        if args[-1] == "1" and not failed:
            failed = True
            raise RuntimeError("Isolated renderer interruption")
        args[3].write_bytes(b"isolated clip")
        return ""

    monkeypatch.setattr("studio.media.run_process", interrupted)
    pipeline = Pipeline(config, db, None, Media(config, db))
    job = SimpleNamespace(stage="render", episode_id=ep.id, revision=ep.revision)
    with pytest.raises(RuntimeError):
        await pipeline.execute(job)
    saved = db.episode(ep.id)
    assert set(saved.scene_previews) == {"first"} and not saved.scene_previews["first"].approved
    finished = await pipeline.execute(job)
    assert set(finished.scene_previews) == {"first", "second"}
    assert calls == ["0", "1", "1"]


@pytest.mark.asyncio
async def test_http_scene_approvals_check_revision_and_queue_selected_render(config, monkeypatch, process):
    monkeypatch.setattr("studio.api.seed", seed_legacy)
    app = create_app(config)
    pipeline = app.state.pipeline
    db = app.state.db
    ep = fixture_episode(config, db)
    ep = await pipeline.execute(SimpleNamespace(stage="render", episode_id=ep.id, revision=ep.revision))
    with TestClient(app) as client:
        url = f"/api/episodes/{ep.id}/scenes/first"
        assert (
            client.post(
                url + "/approve",
                json={"expected_revision": 99, "source_key": ep.scene_previews["first"].source_key},
            ).status_code
            == 409
        )
        result = client.post(
            url + "/approve",
            json={"expected_revision": ep.revision, "source_key": ep.scene_previews["first"].source_key},
        )
        assert result.status_code == 200 and result.json()["scene_previews"]["first"]["approved"]
        rendered = client.post(url + "/render", json={"expected_revision": result.json()["revision"]})
        assert rendered.status_code == 200 and rendered.json()["pending_scene_id"] == "first"
        assert any(job["stage"] == "scene_render" for job in db.jobs())


@pytest.mark.asyncio
async def test_individual_clips_and_episode_links_are_queued_to_r2_before_assembly(config, db, process):
    db.r2_auto_upload = True
    _, ep = await render_fixture(config, db)
    assert not ep.artifacts
    with db.connect() as connection:
        sources = {row[0] for row in connection.execute("SELECT source FROM r2_sources")}
        manifests = [
            json.loads(row[0])
            for row in connection.execute("SELECT payload FROM r2_uploads WHERE payload IS NOT NULL")
        ]
    assert {p.path for p in ep.scene_previews.values()}.issubset(sources)
    latest = next(
        value
        for value in reversed(manifests)
        if value["kind"] == "episodes" and len(value["body"].get("scene_previews", {})) == 2
    )
    assert {item["source"] for item in latest["files"]} == {p.path for p in ep.scene_previews.values()}
    assert all(not p["approved"] for p in latest["body"]["scene_previews"].values())
    assert not any(value["kind"] == "video" for value in manifests)
