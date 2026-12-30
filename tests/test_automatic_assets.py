from types import SimpleNamespace

import pytest

from studio.automatic_assets import AutomaticAssets
from studio.automatic_models import AutomaticAssetPlan, EnvironmentTask
from studio.automatic_research import ResearchBlocked
from studio.db import Conflict, Database
from studio.environment_models import ResearchManifest
from studio.models import EpisodeSpec, QAReport, QARepairPlan, Script, ScriptScene, Status
from studio.pipeline import Pipeline
from studio.qa_repair import apply_repair, prepare_retry


def episode(db):
    series = db.get("series", "main")
    series.update(artwork_approved=True, voice_approved=True)
    db.put("series", series)
    ep = EpisodeSpec(
        id="automatic",
        idea="Truyện cổ tích cần nền xưa",
        created_at=1,
        status=Status.RUNNING,
        checkpoint="auto_assets_pending",
        script_approved=True,
        script=Script(
            title="Bản thử",
            description="",
            hashtags=[],
            scenes=[ScriptScene(id="s1", narration="Lời kể.", visual="Làng xưa")],
        ),
        duration=70,
        qa_feedback=QAReport(passed=False, issues=["Thiếu nền làng xưa"], notes=[]),
        qa_repair=QARepairPlan(
            action="needs_assets",
            scene_ids=["s1"],
            instructions="Tự bổ sung hình nền phù hợp cho cảnh s1.",
            blockers=["Thiếu nền"],
        ),
    )
    db.save_episode(ep)
    return ep


def plan():
    return AutomaticAssetPlan(
        environments=[
            EnvironmentTask(
                key="village",
                name="Làng quê",
                brief="Làng quê xưa với khoảng sân thoáng cho chibi",
                region="Bắc Bộ",
                period="Cổ tích cách điệu",
                research_queries=["Duong Lam village"],
                scene_ids=["s1"],
            )
        ],
        duration_range=(75, 85),
    )


class Runtime:
    calls = 0

    async def run(self, role, context, schema, *args, **kwargs):
        assert role == "art" and kwargs["skill_name"] == "automatic-assets"
        self.calls += 1
        return plan()


class Environments:
    def __init__(self):
        self.projects = {}

    def catalog(self):
        return []

    def create(self, brief):
        self.projects.setdefault(brief.id, {"brief": brief, "heads": {}})

    def heads(self, id):
        return self.projects[id]["heads"]

    def brief(self, id):
        return self.projects[id]["brief"]

    def gate(self, id):
        return {"passed": bool(self.heads(id).get("visual-qa")), "blockers": [], "repairs": []}

    def stale(self, phase, heads):
        return False

    def submit(self, id, phase, submission):
        self.heads(id)[phase] = {"version": 1, "payload": submission.payload}

    async def run(self, id, phase, version, **kwargs):
        payload = {}
        if phase == "environment-design":
            payload = {"cameras": [{"id": "main"}], "variants": [{"id": "day"}], "objects": []}
        if phase == "prop-design":
            payload = {"props": []}
        self.heads(id)[phase] = {"version": 1, "payload": payload}

    async def enqueue_render(self, id, request):
        return {"job": {"id": "image-job"}}

    def collect(self, id, request):
        self.heads(id)["image-generation"] = {"version": 1, "payload": {"assets": []}}


class Artwork:
    def get(self, id):
        return SimpleNamespace(state="completed", result=SimpleNamespace(id="background", version=1))


async def researcher(*args):
    # Explicit isolated fake reference evidence; never submitted to the production DB.
    return ResearchManifest(
        sources=[
            {
                "id": "test",
                "url": "https://example.test/source",
                "title": "Fixture",
                "author": "Fixture",
                "accessed_at": "2026-12-30",
                "rights": "CC0",
                "rights_url": "https://example.test/license",
                "verified": True,
                "evidence": "Synthetic test only",
            }
        ],
        claims=[
            {
                "detail": "Fixture layout",
                "source_ids": ["test"],
                "confidence": "verified",
                "scope": "Synthetic fixture",
            }
        ],
        reference_board=["test"],
    )


@pytest.mark.asyncio
async def test_preparation_runs_existing_phases_once_and_waits_for_human_asset_review(config, db):
    ep = episode(db)
    runtime, env = Runtime(), Environments()
    service = AutomaticAssets(config, db, runtime, environments=env, artwork=Artwork(), researcher=researcher)
    db.capability("vision", True)
    prepared = await service.build(ep)
    assert prepared.checkpoint == "repair_assets_ready" and prepared.status == Status.ASSET_REVIEW
    assert not prepared.assets_approved and not prepared.video_approved
    assert prepared.duration_range == (75, 85)
    project = next(iter(env.projects.values()))
    assert set(project["heads"]) == {
        "visual-research",
        "world-building",
        "art-direction",
        "environment-design",
        "prop-design",
        "image-generation",
        "visual-continuity",
        "visual-qa",
    }
    assert runtime.calls == 1
    # Restarting the job reuses the completed draft and does not repeat paid generation/planning.
    retry = Database(db.path).episode(ep.id)
    await AutomaticAssets(
        config, Database(db.path), runtime, environments=env, artwork=Artwork(), researcher=researcher
    ).build(retry)
    assert runtime.calls == 1


@pytest.mark.asyncio
async def test_missing_research_stops_before_image_quota_and_keeps_plan_for_retry(config, db):
    ep = episode(db)
    runtime, env = Runtime(), Environments()

    async def unavailable(*args):
        raise ResearchBlocked("Nguồn tham chiếu đang tạm thời không truy cập được")

    service = AutomaticAssets(
        config, db, runtime, environments=env, artwork=Artwork(), researcher=unavailable
    )
    with pytest.raises(ResearchBlocked):
        await service.build(ep)
    assert runtime.calls == 1
    assert all("image-generation" not in p["heads"] for p in env.projects.values())
    assert db.capability(service.key(ep))["plan"]
    db.capability("vision", True)
    await AutomaticAssets(
        config, db, runtime, environments=env, artwork=Artwork(), researcher=researcher
    ).build(ep)
    assert runtime.calls == 1


@pytest.mark.asyncio
async def test_pausing_episode_prevents_more_generation(config, db):
    ep = episode(db)
    runtime, env = Runtime(), Environments()
    service = AutomaticAssets(config, db, runtime, environments=env, artwork=Artwork(), researcher=researcher)
    pipeline = Pipeline(config, db, None, None)
    pipeline.action(ep.id, "pause")
    with pytest.raises(Conflict):
        await service.build(ep)
    assert not env.projects


def test_user_approval_resumes_storyboard_or_timing_repair_without_auto_approvals(config, db):
    ep = episode(db)
    service = AutomaticAssets(config, db, Runtime(), environments=Environments(), artwork=Artwork())
    service.resume(ep, plan())
    assert ep.status == Status.RUNNING and ep.checkpoint == "draft"
    assert ep.timing_repair_requested and not ep.script_approved
    assert ep.qa_repair.action == "storyboard" and not ep.video_approved
    ep.duration = 80
    service.resume(ep, plan())
    assert ep.checkpoint == "script_ready"


def test_missing_assets_are_automatically_scheduled_and_existing_blocked_episodes_migrate(db):
    ep = episode(db)
    apply_repair(ep, ep.qa_repair)
    assert ep.checkpoint == "auto_assets_pending" and ep.status == Status.RUNNING
    ep.status, ep.checkpoint = Status.ATTENTION, "qa_repair_blocked"
    assert prepare_retry(ep)
    assert ep.checkpoint == "auto_assets_pending" and ep.revision == 2


@pytest.mark.asyncio
async def test_research_failure_is_saved_as_an_actionable_recoverable_state(config, db):
    ep = episode(db)

    class Service:
        async def build(self, value):
            raise ResearchBlocked("Nguồn tham chiếu chưa đủ căn cứ; cần bổ sung nguồn.")

    pipeline = Pipeline(config, db, None, None)
    pipeline._asset_service = Service()
    db.enqueue(ep, "auto_assets")
    result = await pipeline.execute(db.claim("test", 60), "test")
    assert result.checkpoint == "auto_assets_blocked" and result.status == Status.ATTENTION
    assert result.script == ep.script and not result.video_approved
    retried = pipeline.action(ep.id, "retry", expected_revision=1)
    assert retried.checkpoint == "auto_assets_pending" and retried.revision == 2
