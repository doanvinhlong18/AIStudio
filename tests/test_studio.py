import time
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from studio.api import create_app
from studio.assets import character_svg, store_part, validate_svg
from studio.db import Conflict
from studio.media import narration_chunks, scene_timing
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    AudioSegment,
    CharacterDefinition,
    PartRef,
    ProductionPlan,
    ProductionScene,
    SceneEdit,
    Script,
    ScriptScene,
    Status,
)
from studio.pipeline import Pipeline


def ready(db):
    series = db.get("series", "main")
    series.update(voice_approved=True, artwork_approved=True)
    db.put("series", series)
    for collection in ("parts", "characters"):
        for body in db.list(collection):
            body["approved"] = True
            db.put(collection, body, body["version"])


def script():
    return Script(
        title="Một câu chuyện",
        description="Bản thử",
        hashtags=["chibi"],
        scenes=[
            ScriptScene(id=f"s{i}", location_id="park-day", narration=f"Lời kể cho cảnh {i}.", visual="An đứng trong công viên")
            for i in range(8)
        ],
    )


class FakeMedia:
    async def narrate(self, text):
        return [AudioSegment(text=text, path="artifacts/test.wav", duration=8, cache_key=text)]


class FakeRuntime:
    async def run(self, role, context, schema, *args, **kwargs):
        if role == "creative":
            return script()
        if role == "art":
            return ArtPlan(
                scenes=[
                    ArtScene(
                        id=s["id"],
                        background=PartRef(id="bg-park"),
                        actors=[Actor(character=PartRef(id="an"))],
                    )
                    for s in context["script"]["scenes"]
                ]
            )
        if role == "production":
            return ProductionPlan(
                scenes=[
                    ProductionScene(id=s["id"], camera="static", transition="cut")
                    for s in context["script"]["scenes"]
                ]
            )
        raise AssertionError(role)


def test_seed_candidates_and_svg_safety(db):
    assert len(db.list("parts")) == 23
    assert not any(p["approved"] for p in db.list("parts"))
    char = CharacterDefinition.model_validate(db.get("characters", "an"))
    validate_svg(character_svg(db, char))
    for unsafe in [
        "<script>alert(1)</script>",
        '<image href="https://example.org/a"/>',
        '<rect onload="alert(1)"/>',
        '<path fill="url(https://example.org)"/>',
    ]:
        with pytest.raises(ValueError):
            validate_svg(f'<svg viewBox="0 0 1000 1000">{unsafe}</svg>')


def test_immutable_versions(db):
    from studio.models import AssetPart

    old = AssetPart.model_validate(db.get("parts", "hair-1", 1))
    old.name = "Changed"
    with pytest.raises(Conflict):
        store_part(db, old)
    old.version = 2
    store_part(db, old)
    assert db.get("parts", "hair-1", 1)["name"] != db.get("parts", "hair-1", 2)["name"]


def test_claim_is_atomic_and_expired_lease_recovers(config, db):
    ready(db)
    p = Pipeline(config, db, FakeRuntime(), FakeMedia())
    ep = p.create("Một câu chuyện về sự kiên nhẫn")
    p.action(ep.id, "run")
    p.action(ep.id, "run")
    assert len(db.jobs()) == 1
    with ThreadPoolExecutor(2) as pool:
        values = list(pool.map(lambda owner: db.claim(owner, 60), ["a", "b"]))
    assert sum(v is not None for v in values) == 1
    with db.connect() as c:
        c.execute("UPDATE jobs SET lease_until=?", (time.time() - 1,))
    reclaimed = db.claim("new-owner", 60)
    assert reclaimed and reclaimed.id == next(v for v in values if v).id
    db.finish(reclaimed.id, "old-owner")
    assert db.jobs()[0]["state"] == "running"
    db.finish(reclaimed.id, "new-owner")
    assert db.jobs()[0]["state"] == "completed"


@pytest.mark.asyncio
async def test_approval_gates_and_edit_invalidation(config, db):
    p = Pipeline(config, db, FakeRuntime(), FakeMedia())
    ep = p.create("An và Bình cùng nhau trồng cây")
    with pytest.raises(ValueError):
        p.action(ep.id, "run")
    ready(db)
    p.action(ep.id, "run")
    job = db.claim("test", 60)
    ep = await p.execute(job)
    db.finish(job.id, "test")
    assert ep.status == Status.SCRIPT_REVIEW and ep.duration == 64
    assert not ep.script_approved
    with pytest.raises(ValueError):
        p.action(ep.id, "run")
    ep = p.action(ep.id, "approve_script")
    job = db.claim("test", 60)
    ep = await p.execute(job)
    db.finish(job.id, "test")
    assert ep.assets_approved
    p.schedule(ep)
    job = db.claim("test", 60)
    ep = await p.execute(job)
    db.finish(job.id, "test")
    p.action(ep.id, "pause")
    ep = p.edit_scene(ep.id, "s0", SceneEdit(motion="wave"))
    assert ep.revision == 2 and ep.art.scenes[0].actors[0].motion == "wave"
    assert ep.script_approved and not ep.video_approved and ep.checkpoint == "production_ready"
    ep = p.edit_scene(ep.id, "s0", SceneEdit(narration="Lời kể được thay đổi."))
    assert ep.revision == 3 and not ep.script_approved and not ep.assets_approved
    assert ep.art is not None and ep.dirty_scenes == ["s0"] and not ep.artifacts


def test_subtitle_bounds_and_rounding():
    chunks = narration_chunks(
        "Đây là một câu chuyện dài để kiểm tra phụ đề có đủ chỗ hiển thị và không tràn khỏi màn hình. " * 5
    )
    assert all(len(c.splitlines()) <= 2 and all(len(line) <= 30 for line in c.splitlines()) for c in chunks)
    a = [AudioSegment(text=c, path="x.wav", duration=1.011, cache_key="x") for c in chunks]
    cues, frames = scene_timing(a)
    assert frames == len(a) * 31
    assert cues[-1].end == frames / 30


def test_api_approval_and_path_boundaries(config):
    client = TestClient(create_app(config))
    assert client.get("/api/health").status_code == 200
    assert client.post("/api/series/approve-voice").status_code == 400
    assert client.post("/api/library/approve-seed").status_code == 200
    assert all(p["approved"] for p in client.get("/api/library/parts").json())
    assert client.get("/api/files/models/provenance.json").status_code == 404
    response = client.post(
        "/api/episodes", json={"idea": "Một tập phim mới"}, headers={"Origin": "https://untrusted.example"}
    )
    assert response.status_code == 403
    ep = client.post("/api/episodes", json={"idea": "Một tập phim mới"}).json()
    assert ep["status"] == "draft"
    assert client.get("/api/characters/binh/1/preview").headers["content-type"].startswith("image/png")
    assert client.get("/api/health", headers={"Host": "untrusted.example"}).status_code == 400


def test_expired_owner_and_paused_state_cannot_commit(config, db):
    from studio.db import PausedConflict

    ready(db)
    p = Pipeline(config, db, FakeRuntime(), FakeMedia())
    ep = p.create("Một câu chuyện kiểm tra khả năng phục hồi")
    p.action(ep.id, "run")
    job = db.claim("old", 60)
    with db.connect() as c:
        c.execute("UPDATE jobs SET lease_until=? WHERE id=?", (time.time() - 1, job.id))
    db.claim("new", 60)
    with pytest.raises(Conflict):
        db.save_episode(db.episode(ep.id), expected_revision=1, job_id=job.id, owner="old")
    p.action(ep.id, "pause")
    with pytest.raises(PausedConflict):
        db.save_episode(db.episode(ep.id), expected_revision=1, job_id=job.id, owner="new")
    assert db.episode(ep.id).status == Status.PAUSED


def test_single_worker_and_recovery_from_abrupt_process_exit(config, db):
    import subprocess
    import sys

    assert db.acquire_worker("one") and not db.acquire_worker("two")
    db.capability("worker", {"owner": "one", "heartbeat": time.time() - 20})
    assert db.acquire_worker("two")
    ready(db)
    p = Pipeline(config, db, FakeRuntime(), FakeMedia())
    ep = p.create("Khôi phục một công việc sau khi worker bị dừng")
    p.action(ep.id, "run")
    code = "import os,sys; from pathlib import Path; from studio.db import Database; d=Database(Path(sys.argv[1])); d.claim('crashed',0); os._exit(17)"
    result = subprocess.run([sys.executable, "-c", code, str(db.path)], timeout=15)
    assert result.returncode == 17
    recovered = db.claim("restarted", 60)
    assert recovered and recovered.episode_id == ep.id


@pytest.mark.asyncio
async def test_scene_rewrite_preserves_every_other_storyboard(config, db):
    ready(db)
    p = Pipeline(config, db, FakeRuntime(), FakeMedia())
    ep = p.create("Một câu chuyện về việc giúp đỡ bạn bè")
    p.action(ep.id, "run")

    async def run_next():
        job = db.claim("test", 60)
        result = await p.execute(job)
        db.finish(job.id, "test")
        return result

    ep = await run_next()
    p.action(ep.id, "approve_script")
    ep = await run_next()
    p.schedule(ep)
    ep = await run_next()
    p.action(ep.id, "pause")
    p.edit_scene(ep.id, "s1", SceneEdit(motion="wave"))
    ep = p.edit_scene(ep.id, "s0", SceneEdit(narration="Lời kể mới chỉ cho cảnh đầu."))
    originals = [s.model_dump() for s in ep.art.scenes[1:]]
    p.action(ep.id, "run")
    ep = await run_next()
    p.action(ep.id, "approve_script")
    ep = await run_next()
    assert [s.model_dump() for s in ep.art.scenes[1:]] == originals
    p.schedule(ep)
    ep = await run_next()
    assert ep.dirty_scenes == [] and ep.art.scenes[1].actors[0].motion == "wave"


@pytest.mark.asyncio
async def test_new_candidate_stops_at_asset_gate(config, db):
    from studio.models import AssetPart

    ready(db)

    class NewArt(FakeRuntime):
        async def run(self, role, context, schema, *args, **kwargs):
            result = await super().run(role, context, schema, *args, **kwargs)
            if role == "art":
                result.new_parts = [
                    AssetPart(
                        id="new-bg",
                        name="Bối cảnh mới",
                        kind="background",
                        svg='<svg viewBox="0 0 1000 1000"><rect width="1000" height="1000" fill="#fff"/></svg>',
                    )
                ]
                result.scenes[0].background = PartRef(id="new-bg")
            return result

    p = Pipeline(config, db, NewArt(), FakeMedia())
    ep = p.create("Một câu chuyện có bối cảnh mới")
    p.action(ep.id, "run")
    job = db.claim("test", 60)
    await p.execute(job)
    db.finish(job.id, "test")
    p.action(ep.id, "approve_script")
    job = db.claim("test", 60)
    ep = await p.execute(job)
    db.finish(job.id, "test")
    assert ep.status == Status.ASSET_REVIEW
    with pytest.raises(ValueError):
        p.action(ep.id, "approve_assets")
    part = db.get("parts", "new-bg", 1)
    part["approved"] = True
    db.put("parts", part, 1)
    ep = p.action(ep.id, "approve_assets")
    assert ep.assets_approved and ep.status == Status.RUNNING


@pytest.mark.asyncio
async def test_full_workflow_waits_for_final_human_approval(config, db, monkeypatch):
    from studio.models import QAReport

    ready(db)
    legacy_series = db.get("series", "main")
    legacy_series["review_scenes"] = False
    db.put("series", legacy_series)

    class Runtime(FakeRuntime):
        async def run(self, role, *args, **kwargs):
            return (
                QAReport(passed=True, issues=[], notes=[])
                if role == "quality"
                else await super().run(role, *args, **kwargs)
            )

    class Media(FakeMedia):
        async def render(self, timeline, id, revision):
            path = config.data_dir / "artifacts" / id / str(revision)
            path.mkdir(parents=True)
            (path / "film.mp4").write_bytes(b"fixture")
            return {"video": (path / "film.mp4").relative_to(config.data_dir).as_posix()}

    async def report(path):
        return {
            "format": {"duration": "64"},
            "streams": [
                {
                    "codec_type": "video",
                    "width": 1080,
                    "height": 1920,
                    "codec_name": "h264",
                    "pix_fmt": "yuv420p",
                    "r_frame_rate": "30/1",
                },
                {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000"},
            ],
        }

    monkeypatch.setattr("studio.pipeline.probe", report)
    p = Pipeline(config, db, Runtime(), Media())
    ep = p.create("Một câu chuyện kiểm tra toàn bộ workflow")
    p.action(ep.id, "run")
    for stage in range(5):
        job = db.claim("test", 60)
        assert job
        ep = await p.execute(job)
        db.finish(job.id, "test")
        if ep.status == Status.SCRIPT_REVIEW:
            p.action(ep.id, "approve_script")
        elif ep.status == Status.RUNNING:
            p.schedule(ep)
    assert ep.status == Status.VIDEO_REVIEW and not ep.video_approved
    assert p.action(ep.id, "approve_video").status == Status.APPROVED
