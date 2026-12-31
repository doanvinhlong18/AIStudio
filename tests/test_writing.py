from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from studio.api import create_app
from studio.db import Conflict
from studio.models import (
    AudioSegment,
    EpisodeSpec,
    PartRef,
    Screenplay,
    Status,
    StoryRole,
    WritingCreate,
    WritingRewrite,
    WritingSave,
)
from studio.pipeline import Pipeline
from studio.writing import Writing, compile_screenplay, from_episode


def manuscript(mode="narration"):
    return Screenplay(
        title="Lời hứa bên sân làng",
        logline="Hai người bạn giữ một lời hứa.",
        synopsis="Gặp gỡ, hiểu nhầm rồi cùng giải quyết.",
        roles=[
            dict(id="young", name="Cô bé", description="Hiền, tò mò, áo vải xưa"),
            dict(id="old", name="Ông lão", description="Tóc bạc, kiên nhẫn"),
        ],
        locations=[dict(id="yard-day", name="Sân làng ban ngày", description="Cây đa cạnh cổng")],
        scenes=[
            dict(
                id=f"s{i}",
                location_id="yard-day",
                beat=f"Nhịp {i}",
                visual="Hai người trò chuyện bên cây đa.",
                narration=f"Lời kể nguyên vẹn cảnh {i}." if mode == "narration" else "",
                dialogue=[]
                if mode == "narration"
                else [
                    dict(role_id="young", text=f"Câu hỏi {i}."),
                    dict(role_id="old", text="Ông sẽ giúp cháu."),
                ],
            )
            for i in (1, 2)
        ],
    )


def setup(config, db, mode="narration"):
    pipeline = Pipeline(config, db, None, None)
    service = Writing(config, db, pipeline)
    value = WritingCreate(
        request_key="writing-test-001", idea="Câu chuyện về một lời hứa trong làng", speech_mode=mode
    )
    return service, pipeline, service.create(value), value


def saved(config, db, mode="narration"):
    service, pipeline, ep, value = setup(config, db, mode)
    ep = service.save(ep.id, WritingSave(expected_revision=ep.revision, screenplay=manuscript(mode)))
    return service, pipeline, ep


def test_create_is_atomic_idempotent_and_does_not_require_voice_or_art(config, db):
    service, pipeline, ep, value = setup(config, db)
    assert ep.writing_only and not ep.screenplay_approved and ep.status == Status.DRAFT
    assert ep.checkpoint == "writing_ready" and pipeline.next_stage(ep) is None
    assert not ep.audio and not ep.art and not db.jobs()
    assert service.create(value).id == ep.id and len(db.list("episodes")) == 1
    with pytest.raises(Conflict):
        service.create(value.model_copy(update={"idea": "Yêu cầu khác dùng cùng mã tạo"}))
    for action in ("run", "approve_script", "approve_assets"):
        with pytest.raises(ValueError):
            pipeline.action(ep.id, action, expected_revision=ep.revision)


def test_save_creates_history_and_detects_stale_edit_without_losing_text(config, db):
    service, pipeline, ep, _ = setup(config, db)
    value = WritingSave(expected_revision=ep.revision, screenplay=manuscript())
    new = service.save(ep.id, value)
    assert new.revision == ep.revision + 1 and not db.jobs() and not new.script_approved
    assert db.get("episode_history", ep.id, ep.revision)["screenplay"]["title"] == "Kịch bản chưa đặt tên"
    with pytest.raises(Conflict):
        service.save(ep.id, value)
    assert db.episode(ep.id).screenplay == manuscript()
    assert (
        service.save(ep.id, value.model_copy(update={"expected_revision": new.revision})).revision
        == new.revision
    )


@pytest.mark.asyncio
async def test_rewrite_uses_durable_queue_and_only_creative_without_media(config, db):
    service, pipeline, ep = saved(config, db)
    request = WritingRewrite(expected_revision=ep.revision, instruction="Sửa lời kể tự nhiên hơn")
    queued = service.rewrite(ep.id, request)
    assert service.rewrite(ep.id, request).revision == queued.revision and len(db.jobs()) == 1
    assert pipeline.next_stage(queued) == "writing"
    expected = manuscript()
    expected.scenes[0].narration = "Câu đã biên tập."

    class Runtime:
        async def run(self, role, context, schema, *args, **kw):
            assert role == "creative" and kw["skill_name"] == "screenplay"
            assert context["scene_id"] is None and "Unapproved" in context["source_status"]
            return schema.model_validate(expected.model_dump())

    pipeline.runtime = Runtime()
    job = db.claim("writer", 60)
    result = await pipeline.execute(job, "writer")
    assert (
        result.screenplay == expected
        and result.status == Status.DRAFT
        and pipeline.next_stage(result) is None
    )
    assert not result.screenplay_approved and not result.art and not result.audio and not result.artifacts
    assert len(db.jobs()) == 1


@pytest.mark.asyncio
async def test_single_scene_ai_preserves_roles_locations_and_unrelated_text(config, db):
    service, pipeline, ep = saved(config, db, "dialogue")
    service.rewrite(
        ep.id,
        WritingRewrite(expected_revision=ep.revision, instruction="Lời hỏi thân mật hơn", scene_id="s1"),
    )
    replacement = ep.screenplay.scenes[0].model_copy(deep=True)
    replacement.dialogue[0].text = "Ông ơi, cháu nhờ ông một chút được không?"

    class Runtime:
        async def run(self, role, context, schema, *args, **kw):
            assert context["scene_id"] == "s1"
            return schema.model_validate(replacement.model_dump())

    pipeline.runtime = Runtime()
    result = await pipeline.execute(db.claim("writer", 60), "writer")
    assert result.screenplay.scenes[0] == replacement
    assert result.screenplay.scenes[1] == ep.screenplay.scenes[1]
    assert (
        result.screenplay.roles == ep.screenplay.roles
        and result.screenplay.locations == ep.screenplay.locations
    )
    assert result.screenplay.title == ep.screenplay.title


@pytest.mark.asyncio
async def test_late_ai_result_cannot_replace_a_newer_human_revision(config, db):
    service, pipeline, ep = saved(config, db)
    queued = service.rewrite(
        ep.id, WritingRewrite(expected_revision=ep.revision, instruction="Sửa lời kể tự nhiên hơn")
    )
    new = manuscript()
    new.title = "Bản do người dùng vừa sửa"

    class Runtime:
        async def run(self, role, context, schema, *args, **kw):
            pipeline.action(ep.id, "pause", expected_revision=queued.revision)
            service.save(ep.id, WritingSave(expected_revision=queued.revision, screenplay=new))
            return schema.model_validate(manuscript().model_dump())

    pipeline.runtime = Runtime()
    with pytest.raises(Conflict):
        await pipeline.execute(db.claim("writer", 60), "writer")
    assert db.episode(ep.id).screenplay.title == new.title


def test_pause_recovery_and_promotion_do_not_skip_approval_gates(config, db):
    service, pipeline, ep = saved(config, db)
    queued = service.rewrite(
        ep.id, WritingRewrite(expected_revision=ep.revision, instruction="Sửa lời kể tự nhiên hơn")
    )
    with pytest.raises(Conflict):
        service.save(ep.id, WritingSave(expected_revision=queued.revision, screenplay=manuscript()))
    pipeline.action(ep.id, "pause", expected_revision=queued.revision)
    recovered = Pipeline(config, db, None, None).action(ep.id, "resume", expected_revision=queued.revision)
    assert recovered.checkpoint == "writing_pending" and len(db.jobs()) == 1
    pipeline.action(ep.id, "pause", expected_revision=recovered.revision)
    promoted = service.promote(ep.id, recovered.revision)
    assert not promoted.writing_only and promoted.screenplay_approved and promoted.status == Status.DRAFT
    assert not promoted.script_approved and not promoted.cast_approved and not promoted.assets_approved
    assert not promoted.video_approved and pipeline.next_stage(promoted) == "story_cast"
    assert service.promote(ep.id, recovered.revision).revision == promoted.revision
    with pytest.raises(Conflict):
        service.save(ep.id, WritingSave(expected_revision=promoted.revision, screenplay=manuscript()))


def test_empty_draft_cannot_be_promoted(config, db):
    service, pipeline, ep, _ = setup(config, db)
    with pytest.raises(ValueError):
        service.promote(ep.id, ep.revision)
    assert db.episode(ep.id).writing_only


@pytest.mark.parametrize("mode", ["narration", "dialogue"])
def test_handoff_binds_exact_role_names_text_locations_and_ids(mode):
    draft = manuscript(mode)
    cast = [
        StoryRole(name="Ông lão", character=PartRef(id="elder", version=4)),
        StoryRole(name="Cô bé", character=PartRef(id="girl", version=2)),
    ]
    compiled = compile_screenplay(draft, cast, mode)
    assert [s.id for s in compiled.scenes] == [s.id for s in draft.scenes]
    assert {s.location_id for s in compiled.scenes} == {"yard-day"} and compiled.cast == cast
    if mode == "dialogue":
        assert compiled.scenes[0].dialogue[0].speaker_id == "girl"
        assert [t.text for t in compiled.scenes[0].dialogue] == [t.text for t in draft.scenes[0].dialogue]
    else:
        assert compiled.scenes[0].narration == draft.scenes[0].narration
    with pytest.raises(ValueError):
        compile_screenplay(draft, cast[:1], mode)


@pytest.mark.asyncio
async def test_approved_manuscript_is_compiled_without_another_ai_rewrite(config, db):
    service, pipeline, ep = saved(config, db)
    ep = service.promote(ep.id, ep.revision)
    ep.prepared_cast = [
        StoryRole(name=r.name, character=PartRef(id=id)) for r, id in zip(ep.screenplay.roles, ("an", "binh"))
    ]
    ep.cast_approved = True
    ep.status = Status.RUNNING
    db.save_episode(ep)

    class Media:
        async def narrate(self, text):
            return [AudioSegment(text=text, path="artifacts/test.wav", duration=35, cache_key=text)]

    class Runtime:
        async def run(self, *args, **kw):
            raise AssertionError("Approved screenplay must not be rewritten")

    pipeline.media = Media()
    pipeline.runtime = Runtime()
    result = await pipeline.execute(SimpleNamespace(episode_id=ep.id, revision=ep.revision, stage="creative"))
    assert result.status == Status.SCRIPT_REVIEW and not result.script_approved
    assert result.script.scenes[0].narration == manuscript().scenes[0].narration
    assert result.duration == 70


def test_api_copy_history_and_validation_preserve_source_video(config):
    client = TestClient(create_app(config))
    payload = dict(
        request_key="api-writing-001",
        idea="Chuyện một người bạn giữ lời hứa",
        speech_mode="dialogue",
        target_seconds=75,
    )
    created = client.post("/api/writing", json=payload)
    assert created.status_code == 200
    ep = created.json()
    draft = manuscript("dialogue").model_dump()
    r = client.put(f"/api/writing/{ep['id']}", json=dict(expected_revision=ep["revision"], screenplay=draft))
    assert r.status_code == 200
    assert len(client.get(f"/api/writing/{ep['id']}/history").json()) == 1
    assert (
        client.put(
            f"/api/writing/{ep['id']}", json=dict(expected_revision=ep["revision"], screenplay=draft)
        ).status_code
        == 409
    )
    source = client.app.state.db.episode(ep["id"])
    before = source.model_dump()
    copied = client.post(
        "/api/writing", json={**payload, "request_key": "api-writing-copy", "source_episode_id": ep["id"]}
    ).json()
    assert copied["screenplay"] == draft and copied["id"] != ep["id"]
    assert client.app.state.db.episode(ep["id"]).model_dump() == before
    invalid = manuscript().model_dump()
    invalid["scenes"][0]["location_id"] = "missing"
    with pytest.raises(ValidationError):
        Screenplay.model_validate(invalid)


def test_import_preserves_explicit_location_ids_without_a_storyboard():
    cast = [
        StoryRole(name="Cô bé", character=PartRef(id="an")),
        StoryRole(name="Ông lão", character=PartRef(id="binh")),
    ]
    script = compile_screenplay(manuscript(), cast, "narration")
    ep = EpisodeSpec(id="source", idea="fixture", created_at=0, script=script)
    restored = from_episode(ep)
    assert {s.location_id for s in restored.scenes} == {"yard-day"}


@pytest.mark.asyncio
async def test_one_scene_can_be_polished_while_other_draft_scenes_are_incomplete(config, db):
    service, pipeline, ep = saved(config, db)
    draft = ep.screenplay.model_copy(deep=True)
    draft.scenes[1].visual = draft.scenes[1].narration = ""
    ep = service.save(ep.id, WritingSave(expected_revision=ep.revision, screenplay=draft))
    service.rewrite(
        ep.id,
        WritingRewrite(expected_revision=ep.revision, instruction="Sửa riêng cảnh mở đầu", scene_id="s1"),
    )

    class Runtime:
        async def run(self, role, context, schema, *args, **kw):
            wrong = draft.scenes[0].model_dump()
            wrong["id"] = "s2"
            with pytest.raises(ValidationError):
                schema.model_validate(wrong)
            return schema.model_validate(draft.scenes[0].model_dump())

    pipeline.runtime = Runtime()
    result = await pipeline.execute(db.claim("writer", 60), "writer")
    assert not result.screenplay.scenes[1].narration and not result.screenplay.scenes[1].visual
    assert result.screenplay.scenes[0] == draft.scenes[0]


def test_qa_cannot_rewrite_an_approved_manuscript(config, db):
    from studio.models import QARepairPlan
    from studio.qa_repair import apply_repair

    service, pipeline, ep = saved(config, db)
    ep = service.promote(ep.id, ep.revision)
    before = ep.screenplay.model_dump()
    apply_repair(
        ep,
        QARepairPlan(
            action="script",
            scene_ids=["s1"],
            instructions="Rút ngắn lời để vừa thời lượng",
            script_edits=[dict(scene_id="s1", narration="Lời khác.")],
        ),
    )
    assert ep.status == Status.ATTENTION and ep.checkpoint == "qa_repair_blocked"
    assert ep.screenplay.model_dump() == before and ep.screenplay_approved


@pytest.mark.asyncio
async def test_timing_repair_never_rewrites_locked_manuscript_text(config, db):
    service, pipeline, ep = saved(config, db)
    ep = service.promote(ep.id, ep.revision)
    ep.prepared_cast = [
        StoryRole(name=r.name, character=PartRef(id=id)) for r, id in zip(ep.screenplay.roles, ("an", "binh"))
    ]
    ep.cast_approved = True
    ep.timing_repair_requested = True
    ep.status = Status.RUNNING
    db.save_episode(ep)

    class Media:
        async def narrate(self, text):
            return [AudioSegment(text=text, path="artifacts/test.wav", duration=3, cache_key=text)]

    class Runtime:
        async def run(self, *args, **kw):
            raise AssertionError("A timing repair cannot rewrite locked text")

    pipeline.media, pipeline.runtime = Media(), Runtime()
    with pytest.raises(ValueError, match="cần sửa về"):
        await pipeline.execute(SimpleNamespace(episode_id=ep.id, revision=ep.revision, stage="creative"))
    assert db.episode(ep.id).script.scenes[0].narration == manuscript().scenes[0].narration
