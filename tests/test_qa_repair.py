import time

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from studio.api import create_app
from studio.db import Conflict, Database
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    AudioSegment,
    EpisodeSpec,
    PartRef,
    ProductionPlan,
    ProductionScene,
    QAReport,
    QARepairPlan,
    QAScriptFix,
    ScenePlan,
    Script,
    ScriptScene,
    Status,
    Timeline,
)
from studio.pipeline import Pipeline
from studio.qa_repair import repair_schema


def failed_episode(db):
    series = db.get("series", "main")
    series.update(artwork_approved=True, voice_approved=True)
    db.put("series", series)
    for collection in ("parts", "characters"):
        for value in db.active_library(collection, all_versions=True):
            value["approved"] = True
            db.put(collection, value, value["version"])
    char = db.active_library("characters")[0]
    background = next(p for p in db.active_library("parts") if p["kind"] == "background")
    scenes = [
        ScriptScene(id=f"s{i}", narration=f"Lời kể cảnh {i}.", visual="Hai người trong vườn")
        for i in range(1, 4)
    ]
    art = ArtPlan(
        scenes=[
            ArtScene(
                id=s.id,
                background=PartRef(id=background["id"], version=background["version"]),
                actors=[Actor(character=PartRef(id=char["id"], version=char["version"]))],
            )
            for s in scenes
        ]
    )
    audio = {
        s.id: [AudioSegment(text=s.narration, path=f"artifacts/{s.id}.wav", duration=20, cache_key=s.id)]
        for s in scenes
    }
    ep = EpisodeSpec(
        id="failed-video",
        idea="Câu chuyện kiểm thử sửa QA",
        created_at=time.time(),
        script=Script(title="Bản thử", description="", hashtags=[], scenes=scenes),
        art=art,
        production=ProductionPlan(
            scenes=[ProductionScene(id=s.id, camera="static", transition="cut") for s in scenes]
        ),
        audio=audio,
        duration=60,
        script_approved=True,
        assets_approved=True,
        qa=QAReport(passed=False, issues=["s2: Bố cục cần sửa."], notes=[]),
        artifacts={"video": "artifacts/old/video.mp4", "thumbnail": "artifacts/old/thumbnail.png"},
        status=Status.ATTENTION,
        checkpoint="video_ready",
        error="s2: Bố cục cần sửa.",
        timeline=Timeline(
            scenes=[
                ScenePlan(**s.model_dump(), duration_frames=600, audio=audio[s.id], cues=[])
                for s in art.scenes
            ],
            characters=[],
            parts=[],
        ),
    )
    db.save_episode(ep)
    return ep


def plan(action="storyboard", **kwargs):
    return QARepairPlan(
        action=action,
        scene_ids=["s2"],
        instructions="Chỉ sửa cảnh s2 theo đúng báo cáo QA, giữ những cảnh còn lại.",
        **kwargs,
    )


class Runtime:
    def __init__(self, repair):
        self.repair, self.calls, self.art_context = repair, 0, None

    async def run(self, role, context, schema, *args, **kwargs):
        if role == "quality":
            assert kwargs["skill_name"] == "qa-repair"
            assert context["qa_feedback"]["passed"] is False
            self.calls += 1
            return schema.model_validate(self.repair.model_dump())
        assert role == "art"
        assert context["expected_scene_ids"] == ["s2"]
        assert context["repair_instructions"] == self.repair.instructions
        self.art_context = context
        return schema.model_validate(
            {
                "scenes": [
                    {
                        "id": "s2",
                        "background": {"id": "bg-park", "version": 1},
                        "actors": [{"character": {"id": "an", "version": 1}, "x": 0.7}],
                    }
                ]
            }
        )


def test_api_retry_after_failed_qa_queues_recovery_and_preserves_the_previous_version(config):
    app = create_app(config)
    ep = failed_episode(app.state.db)
    client = TestClient(app)
    response = client.post(
        f"/api/episodes/{ep.id}/actions", json={"action": "retry", "expected_revision": ep.revision}
    )
    assert response.status_code == 200
    current = response.json()
    assert current["revision"] == 2 and current["checkpoint"] == "qa_repair_pending"
    assert current["status"] == "running" and current["qa_feedback"]["passed"] is False
    assert current["script"] == ep.script.model_dump() and current["artifacts"] == ep.artifacts
    assert app.state.db.get("episode_history", ep.id, 1) == ep.model_dump(mode="json")
    assert [j["stage"] for j in app.state.db.jobs()] == ["qa_repair"]
    assert client.post(f"/api/episodes/{ep.id}/actions", json={"action": "retry"}).status_code == 200
    assert len(app.state.db.jobs()) == 1
    assert client.post(f"/api/episodes/{ep.id}/actions", json={"action": "approve_video"}).status_code == 400
    assert (
        client.post(
            f"/api/episodes/{ep.id}/actions", json={"action": "retry", "expected_revision": 1}
        ).status_code
        == 409
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "action,stage", [("storyboard", "art"), ("production", "production"), ("render", "render")]
)
async def test_recovery_routes_to_the_responsible_stage_and_preserves_approved_inputs(
    config, db, action, stage
):
    ep = failed_episode(db)
    runtime = Runtime(plan(action))
    pipeline = Pipeline(config, db, runtime, None)
    pipeline.action(ep.id, "retry", expected_revision=1)
    job = db.claim("test", 60)
    result = await pipeline.execute(job, "test")
    assert pipeline.next_stage(result) == stage
    assert result.dirty_scenes == ["s2"]
    assert result.script == ep.script and result.audio == ep.audio and result.voice_cast == ep.voice_cast
    assert result.script_approved and not result.video_approved and result.qa is None
    assert result.art.scenes[0] == ep.art.scenes[0] and result.art.scenes[2] == ep.art.scenes[2]
    assert not result.artifacts and result.timeline is None
    # A crash after the plan was applied cannot call the model/apply it a second time.
    restarted = Pipeline(config, Database(db.path), runtime, None)
    assert (await restarted.execute(job, "test")).revision == 2 and runtime.calls == 1
    db.finish(job.id, "test")
    pipeline.schedule(result)
    next_job = db.claim("test", 60)
    assert next_job.stage == stage
    if action == "storyboard":
        repaired = await pipeline.execute(next_job, "test")
        assert repaired.art.scenes[1].actors[0].x == 0.7
        assert repaired.art.scenes[0] == ep.art.scenes[0] and repaired.art.scenes[2] == ep.art.scenes[2]


@pytest.mark.asyncio
async def test_missing_assets_are_explained_without_rendering_or_approving_and_can_be_rechecked(config, db):
    ep = failed_episode(db)
    ep.auto_repair = False
    db.save_episode(ep)
    runtime = Runtime(plan("needs_assets", blockers=["Cần nền làng quê xưa đã được tạo và duyệt."]))
    pipeline = Pipeline(config, db, runtime, None)
    pipeline.action(ep.id, "retry")
    job = db.claim("test", 60)
    blocked = await pipeline.execute(job, "test")
    db.finish(job.id, "test")
    assert blocked.status == Status.ATTENTION and blocked.checkpoint == "qa_repair_blocked"
    assert blocked.qa_repair.blockers and pipeline.next_stage(blocked) is None
    assert blocked.artifacts == ep.artifacts and blocked.script == ep.script
    assert not blocked.video_approved and not any(j["stage"] == "render" for j in db.jobs())
    recheck = pipeline.action(ep.id, "retry", expected_revision=2)
    assert recheck.revision == 3 and recheck.checkpoint == "qa_repair_pending"
    runtime.repair = plan("production")
    resolved = await pipeline.execute(db.claim("test", 60), "test")
    assert resolved.status == Status.RUNNING and pipeline.next_stage(resolved) == "production"


@pytest.mark.asyncio
async def test_automatic_script_correction_requires_a_new_human_script_review(config, db):
    ep = failed_episode(db)
    repair = plan("script", script_edits=[QAScriptFix(scene_id="s2", narration="Lời kể mới cho cảnh hai.")])
    runtime = Runtime(repair)

    class Media:
        async def narrate(self, text):
            return [AudioSegment(text=text, path="artifacts/fixture.wav", duration=20, cache_key=text)]

    pipeline = Pipeline(config, db, runtime, Media())
    pipeline.action(ep.id, "retry")
    job = db.claim("test", 60)
    edited = await pipeline.execute(job, "test")
    db.finish(job.id, "test")
    assert edited.script.scenes[1].narration == repair.script_edits[0].narration
    assert edited.script.scenes[0] == ep.script.scenes[0] and edited.script.scenes[2] == ep.script.scenes[2]
    assert not edited.script_approved and not edited.assets_approved
    pipeline.schedule(edited)
    reviewed = await pipeline.execute(db.claim("test", 60), "test")
    assert reviewed.status == Status.SCRIPT_REVIEW and not reviewed.script_approved
    assert not any(j["stage"] == "render" for j in db.jobs())


@pytest.mark.asyncio
async def test_rerender_receives_only_affected_scene_ids_for_cache_refresh(config, db):
    ep = failed_episode(db)

    class Media:
        async def render(self, timeline, id, revision, *, refresh_scene_ids=None):
            assert refresh_scene_ids == ["s2"]
            return {"video": "artifacts/new.mp4"}

    pipeline = Pipeline(config, db, Runtime(plan("render")), Media())
    pipeline.action(ep.id, "retry")
    job = db.claim("test", 60)
    result = await pipeline.execute(job, "test")
    db.finish(job.id, "test")
    pipeline.schedule(result)
    rendered = await pipeline.execute(db.claim("test", 60), "test")
    assert rendered.checkpoint == "render_ready" and rendered.qa is None and not rendered.video_approved


def test_recovery_cannot_invent_scenes_mutate_unrelated_script_or_issue_approval():
    with pytest.raises(ValidationError):
        repair_schema(["s1"]).model_validate(plan().model_dump())
    for value in (
        {"action": "approve_video"},
        {"action": "needs_assets", "blockers": []},
        {"action": "render", "blockers": ["Missing background"]},
        {"action": "script", "script_edits": []},
        {"action": "script", "script_edits": [{"scene_id": "s1", "narration": "Changed"}]},
    ):
        with pytest.raises(ValidationError):
            QARepairPlan.model_validate({**plan().model_dump(), **value})


@pytest.mark.asyncio
async def test_stale_qa_recovery_cannot_overwrite_a_newer_edit(config, db):
    ep = failed_episode(db)

    class RuntimeWithConcurrentEdit(Runtime):
        async def run(self, *args, **kwargs):
            result = await super().run(*args, **kwargs)
            newer = db.episode(ep.id)
            newer.revision += 1
            newer.idea = "Ý tưởng người dùng vừa sửa"
            db.save_episode(newer)
            return result

    pipeline = Pipeline(config, db, RuntimeWithConcurrentEdit(plan()), None)
    pipeline.action(ep.id, "retry")
    with pytest.raises(Conflict):
        await pipeline.execute(db.claim("test", 60), "test")
    assert db.episode(ep.id).idea == "Ý tưởng người dùng vừa sửa"
    assert db.episode(ep.id).qa_repair is None
