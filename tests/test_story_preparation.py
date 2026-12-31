"""Isolated story-cast fixtures; no paid generation or production approvals."""

import io
import time
from types import SimpleNamespace

import pytest
from PIL import Image
from pydantic import ValidationError

from studio.assets import digest
from studio.db import Conflict
from studio.models import (
    Actor,
    ArtScene,
    AssetPart,
    CastBlueprint,
    CastVisualQA,
    CharacterDefinition,
    EpisodeSpec,
    PartRef,
    RasterImage,
    Script,
    ScriptScene,
    SpriteBinding,
    Status,
    StoryRole,
    StudioReviewApproval,
)
from studio.pipeline import Pipeline
from studio.story_cast import StoryCastBlocked, StoryCastPreparation, locked_script_schema


def blueprint():
    return CastBlueprint(
        title="Truyện thử",
        world="Thế giới cổ tích Việt Nam cách điệu, cùng nét mực đen.",
        palette="nâu đất, đỏ trầm, vàng nhạt",
        roles=[
            dict(
                key=key,
                name=name,
                design=dict(
                    period="Cổ tích cách điệu",
                    region="Việt Nam",
                    appearance=appearance,
                    clothing=clothing,
                    requirements=requirements,
                ),
            )
            for key, name, appearance, clothing, requirements in [
                (
                    "woodcutter",
                    "Thạch Sanh",
                    "Chàng trai khỏe mạnh, tóc đen búi gọn.",
                    "Áo vải thô màu nâu, khăn buộc truyền thống.",
                    ["tóc búi", "áo vải thô"],
                ),
                (
                    "king",
                    "Nhà vua",
                    "Người đàn ông cao tuổi có râu bạc.",
                    "Triều phục vàng cổ cách điệu, mũ trang trọng.",
                    ["râu bạc", "triều phục vàng"],
                ),
            ]
        ],
    )


class Drawings:
    def __init__(self, cfg, db):
        self.cfg, self.db, self.jobs, self.requests = cfg, db, {}, []

    def get(self, id):
        return self.jobs[id]

    async def capability_status(self):
        return {"installed": True, "image_capability": {"available": True}}

    def enqueue(self, request, **kwargs):
        self.requests.append(request)
        raw = io.BytesIO()
        Image.new("RGBA", (64, 64), (90, 50, len(self.requests), 180)).save(raw, "PNG")
        sha = digest({"test-image": len(self.requests)})
        from hashlib import sha256

        sha = sha256(raw.getvalue()).hexdigest()
        path = self.cfg.data_dir / f"library/images/{sha}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw.getvalue())
        char = (
            CharacterDefinition(
                id=request.new_character.id,
                name=request.new_character.name,
                render_mode="sprite",
                base_sprite=PartRef(id=request.asset_id),
            )
            if request.new_character
            else CharacterDefinition.model_validate(
                self.db.get("characters", request.sprite.character.id, request.sprite.character.version)
            )
        )
        part = AssetPart(
            id=request.asset_id,
            name=request.name,
            kind="sprite",
            image=RasterImage(path=f"library/images/{sha}.png", sha256=sha, width=64, height=64),
            sprite=request.sprite or SpriteBinding(character=PartRef(id=char.id)),
        )
        self.db.put("parts", part)
        self.db.put("characters", char)
        id = digest({"request_key": request.request_key})[:24]
        self.jobs[id] = SimpleNamespace(id=id, state="completed", result=PartRef(id=part.id), error=None)
        return self.jobs[id]


class Runtime:
    def __init__(self, fail_role=None, failures=0):
        self.calls = []
        self.fail_role = fail_role
        self.failures = failures

    async def run(self, role, context, schema, *args, **kwargs):
        self.calls.append((role, context, kwargs))
        if schema is CastBlueprint:
            return blueprint()
        required = context["role"]["design"]["requirements"]
        failed = context["role"]["key"] == self.fail_role and self.failures > 0
        if failed:
            self.failures -= 1
        return CastVisualQA(
            passed=not failed, issues=["Thiếu triều phục"] if failed else [], checked_requirements=required
        )


@pytest.fixture
def cast(config, db):
    ep = EpisodeSpec(
        id="cast-fixture",
        idea="Một truyện thử cổ tích Việt Nam",
        created_at=time.time(),
        cast_mode="story",
        status=Status.RUNNING,
        checkpoint="story_cast_pending",
        visual_style="flat_2d",
        style_snapshot="Nét đen và màu phẳng",
    )
    db.save_episode(ep)
    db.capability("vision", True)
    art = Drawings(config, db)
    runtime = Runtime()
    return ep, StoryCastPreparation(config, db, runtime, None, art)


@pytest.mark.asyncio
async def test_generates_matching_new_identities_and_requires_review(cast, db):
    ep, service = cast
    before = db.get("characters", "an")
    ep = await service.build(ep, {})
    assert ep.status == Status.ASSET_REVIEW and ep.checkpoint == "story_cast_ready"
    assert len(ep.prepared_cast) == 2 and not ep.cast_approved and not ep.script
    assert all(r.character.id not in {"an", "binh"} for r in ep.prepared_cast)
    assert all(not db.get("characters", r.character.id)["approved"] for r in ep.prepared_cast)
    assert db.get("characters", "an") == before
    db.save_episode(ep)
    review = service.review(ep)
    with pytest.raises(Conflict):
        service.approve(ep, StudioReviewApproval(revision=ep.revision, snapshot="0" * 64))
    ep = service.approve(ep, StudioReviewApproval(revision=ep.revision, snapshot=review.snapshot))
    assert ep.cast_approved and ep.status == Status.RUNNING and ep.checkpoint == "draft"
    assert not ep.script_approved and not ep.video_approved
    assert all(db.get("characters", r.character.id)["approved"] for r in ep.prepared_cast)


@pytest.mark.asyncio
async def test_visual_failure_repairs_only_one_role_and_restart_reuses_finished_jobs(cast, db, config):
    ep, service = cast
    service.runtime = Runtime("king", 1)
    ep = await service.build(ep, {})
    assert len(service.artwork.requests) == 3
    assert [r.name for r in service.artwork.requests] == ["Thạch Sanh", "Nhà vua", "Nhà vua"]
    assert "Thiếu triều phục" in service.artwork.requests[-1].prompt
    running = db.episode(ep.id)
    await StoryCastPreparation(config, db, service.runtime, None, service.artwork).build(running, {})
    assert len(service.artwork.requests) == 3


@pytest.mark.asyncio
async def test_retry_budget_is_bounded_and_explicit_retry_keeps_good_roles(cast, db):
    ep, service = cast
    service.runtime = Runtime("king", 10)
    with pytest.raises(StoryCastBlocked, match="hai lượt sửa"):
        await service.build(ep, {})
    assert len(service.artwork.requests) == 4
    with pytest.raises(StoryCastBlocked):
        await service.build(ep, {})
    assert len(service.artwork.requests) == 4
    service.runtime.failures = 0
    ep.revision += 1
    db.save_episode(ep)
    await service.build(ep, {})
    assert len(service.artwork.requests) == 5
    assert service.artwork.requests[-1].name == "Nhà vua"


@pytest.mark.asyncio
async def test_vision_pause_and_wrong_reuse_do_not_bypass_preflight(cast, db):
    ep, service = cast
    db.capability("vision", False)
    with pytest.raises(StoryCastBlocked):
        await service.build(ep, {})
    assert not service.artwork.requests
    role = blueprint().roles[1]
    role.reuse = PartRef(id="binh")
    char = db.get("characters", "binh")
    char["approved"] = True
    db.put("characters", char)
    assert service.reusable(role, ep) is None
    ep.status = Status.PAUSED
    db.save_episode(ep)
    db.capability("vision", True)
    with pytest.raises(Conflict):
        await service.build(ep, {})


@pytest.mark.asyncio
async def test_new_mode_routes_to_cast_and_script_cannot_substitute_library(cast, db, config):
    ep, service = cast
    series = db.get("series", "main")
    series.update(cast_mode="story", voice_approved=True, artwork_approved=False)
    db.put("series", series)
    pipeline = Pipeline(config, db, None, None)
    new = pipeline.create("Thiết kế truyện cổ tích hoàn toàn mới")
    pipeline.action(new.id, "run")
    assert db.jobs()[0]["stage"] == "story_cast"
    ep = await service.build(ep, {})
    db.save_episode(ep)
    ep = service.approve(ep, StudioReviewApproval(revision=ep.revision, snapshot=service.review(ep).snapshot))
    ep.script = Script(
        title="Sai vai",
        description="",
        hashtags=[],
        cast=[StoryRole(name="Nhà vua", character=PartRef(id="an"))],
        scenes=[ScriptScene(id="s1", narration="Một ngày.", visual="Sân làng")],
    )
    with pytest.raises(ValueError, match="đúng dàn"):
        pipeline.validate_speech(ep)


@pytest.mark.asyncio
async def test_rebuild_preserves_old_script_and_does_not_overwrite_library(cast, db, config):
    ep, service = cast
    ep.status = Status.SCRIPT_REVIEW
    ep.script = Script(
        title="Truyện thử",
        description="",
        hashtags=[],
        cast=[
            StoryRole(name="Thạch Sanh", character=PartRef(id="an")),
            StoryRole(name="Nhà vua", character=PartRef(id="binh")),
        ],
        scenes=[
            ScriptScene(id="s1", narration="Một ngày nọ, Thạch Sanh tới gặp nhà vua.", visual="Sân điện")
        ],
    )
    db.save_episode(ep)
    text = ep.script.scenes[0].narration
    pipeline = Pipeline(config, db, None, None)
    ep = pipeline.action(ep.id, "rebuild_cast", expected_revision=ep.revision)
    assert ep.revision == 2 and not ep.script_approved
    ep = await service.build(ep, {})
    db.save_episode(ep)
    ep = service.approve(ep, StudioReviewApproval(revision=ep.revision, snapshot=service.review(ep).snapshot))
    assert ep.script.scenes[0].narration == text
    assert ep.script.cast == ep.prepared_cast
    assert [r.name for r in ep.script.cast] == ["Thạch Sanh", "Nhà vua"]


def test_four_actors_are_supported_and_mixed_periods_are_rejected():
    assert (
        len(
            ArtScene(
                id="s1",
                background=PartRef(id="bg"),
                actors=[
                    Actor(character=PartRef(id=str(i)), x=x, scale=0.75)
                    for i, x in enumerate([0.18, 0.4, 0.62, 0.82])
                ],
            ).actors
        )
        == 4
    )
    plan = blueprint().model_dump()
    plan["roles"][1]["design"]["period"] = "hiện đại"
    with pytest.raises(ValidationError):
        CastBlueprint.model_validate(plan)


@pytest.mark.asyncio
async def test_voice_samples_are_explicitly_reviewed_and_changed_audio_invalidates_snapshot(cast, db, config):
    import wave
    from studio.models import AudioSegment
    from studio.voices import voice_manifest

    ep, service = cast
    plan = blueprint()
    presets = voice_manifest()["presets"]
    for role, preset in zip(plan.roles, presets):
        role.voice_preset = preset["id"]

    class Dialogue:
        async def dialogue(self, scenes, profiles):
            id = scenes[0].dialogue[0].speaker_id
            relative = f"artifacts/sample-{id}.wav"
            with wave.open(str(config.data_dir / relative), "wb") as output:
                output.setparams((1, 2, 22050, 0, "NONE", "not compressed"))
                output.writeframes(b"\x00\x00" * 2205)
            return {
                "sample": [
                    AudioSegment(
                        text="Isolated test sample", path=relative, duration=0.1, cache_key=id, speaker_id=id
                    )
                ]
            }

    runtime = service.runtime

    async def run(role, context, schema, *args, **kwargs):
        if schema is CastBlueprint:
            return plan
        return await runtime.run(role, context, schema, *args, **kwargs)

    service.runtime = SimpleNamespace(run=run)
    service.media = Dialogue()
    ep.speech_mode = "dialogue"
    db.save_episode(ep)
    ep = await service.build(ep, {})
    assert all(not v.approved for v in ep.voice_cast.values())
    db.save_episode(ep)
    review = service.review(ep)
    assert len(review.voice_samples) == 2
    path = config.data_dir / review.voice_samples[0].path
    path.write_bytes(path.read_bytes() + b"changed")
    with pytest.raises(Conflict):
        service.approve(ep, StudioReviewApproval(revision=ep.revision, snapshot=review.snapshot))
    assert all(not db.get("characters", r.character.id)["approved"] for r in ep.prepared_cast)


@pytest.mark.asyncio
async def test_missing_story_pose_keeps_identity_and_review_gate(cast, db, config):
    from studio.models import ArtPlan
    from studio.performance import PerformancePreparation

    ep, service = cast
    ep = await service.build(ep, {})
    ref = ep.prepared_cast[0].character
    before = db.get("characters", ref.id)
    ep.art = ArtPlan(
        scenes=[
            ArtScene(
                id="s1",
                background=PartRef(id="bg-park"),
                actors=[Actor(character=ref, expression="happy", motion="wave")],
            )
        ]
    )
    ep.status = Status.RUNNING
    db.save_episode(ep)
    await PerformancePreparation(config, db, None, service.artwork).prepare_poses(ep)
    actor = ep.art.scenes[0].actors[0]
    part = AssetPart.model_validate(db.get("parts", actor.sprite.id, actor.sprite.version))
    assert part.sprite.character == ref and part.sprite.motion == "wave" and part.sprite.expression == "happy"
    assert not part.approved and db.get("characters", ref.id) == before


def test_locked_script_contract_rejects_renaming_or_recasting():
    cast = [StoryRole(name="Nhà vua", character=PartRef(id="king"))]
    schema = locked_script_schema(cast)
    payload = dict(
        title="Truyện thử",
        description="",
        hashtags=[],
        cast=[r.model_dump() for r in cast],
        scenes=[dict(id="s1", narration="Một ngày.", visual="Sân điện")],
    )
    assert schema.model_validate(payload).cast == cast
    payload["cast"][0]["character"]["id"] = "modern-boy"
    with pytest.raises(ValidationError):
        schema.model_validate(payload)


@pytest.mark.asyncio
async def test_requested_camera_angle_gets_own_bound_pose_and_scoped_qa_repair(cast, db, config):
    from studio.models import ArtPlan, PoseVisualQA
    from studio.performance import PerformancePreparation

    ep, service = cast
    ep = await service.build(ep, {})
    ref = ep.prepared_cast[0].character
    base = PartRef.model_validate(db.get("characters", ref.id)["base_sprite"])
    ep.art = ArtPlan(
        scenes=[
            ArtScene(
                id="s1",
                background=PartRef(id="bg-park"),
                actors=[Actor(character=ref, sprite=base, view="three_quarter")],
            )
        ]
    )
    ep.status = Status.RUNNING
    db.save_episode(ep)

    class Inspect:
        calls = 0

        async def run(self, role, context, schema, *args, **kwargs):
            self.calls += 1
            assert len(kwargs["images"]) == 2
            return PoseVisualQA(
                passed=self.calls > 1,
                issues=["Face is frontal, turn it screen-right"] if self.calls == 1 else [],
                view=context["requested"]["view"] if self.calls > 1 else "front",
                facing="right",
            )

    runtime = Inspect()
    preparation = PerformancePreparation(config, db, runtime, service.artwork)
    await preparation.prepare_poses(ep)
    posed = ep.art.scenes[0].actors[0].sprite
    part = AssetPart.model_validate(db.get("parts", posed.id, posed.version))
    assert part.sprite.view == "three_quarter" and part.sprite.facing == "right"
    assert part.sprite.character == ref and not part.approved
    assert runtime.calls == 2
    count = len(service.artwork.requests)
    await preparation.prepare_poses(ep)
    assert len(service.artwork.requests) == count and runtime.calls == 2
    assert db.get("characters", ref.id)["base_sprite"] == base.model_dump()
    ep.art.scenes[0].actors[0].view = "profile"
    await preparation.prepare_poses(ep)
    assert ep.art.scenes[0].actors[0].sprite != posed


def test_gaze_and_movement_reject_invalid_targets_and_duplicate_keys():
    from studio.models import SceneEdit

    for extra in [{"look_at": "missing"}, {"look_at": "a"}, {"gaze": [{"at": 0.5, "look_at": "missing"}]}]:
        with pytest.raises(ValidationError):
            ArtScene(id="s1", background=PartRef(id="bg"), actors=[Actor(character=PartRef(id="a"), **extra)])
    for track in [
        [{"at": 0.8, "x": 0.4}, {"at": 0.2, "x": 0.5}],
        [{"at": 0.2, "x": 0.4}, {"at": 0.2, "x": 0.5}],
    ]:
        with pytest.raises(ValidationError):
            Actor(character=PartRef(id="a"), positions=track)
    assert SceneEdit(actor_index=3, facing="left").actor_index == 3
    assert SceneEdit(look_at=None).model_fields_set == {"look_at"}


@pytest.mark.asyncio
async def test_view_edit_queues_pose_preparation_even_for_still_animation(cast, db, config):
    from studio.models import ArtPlan, SceneEdit

    ep, service = cast
    ep = await service.build(ep, {})
    db.save_episode(ep)
    ep = service.approve(ep, StudioReviewApproval(revision=ep.revision, snapshot=service.review(ep).snapshot))
    ref = ep.prepared_cast[0].character
    base = PartRef.model_validate(db.get("characters", ref.id)["base_sprite"])
    ep.script = Script(
        title="Fixture",
        description="",
        hashtags=[],
        cast=ep.prepared_cast,
        scenes=[ScriptScene(id="s1", narration="Lời kể.", visual="Sân làng")],
    )
    ep.art = ArtPlan(
        scenes=[
            ArtScene(id="s1", background=PartRef(id="bg-park"), actors=[Actor(character=ref, sprite=base)])
        ]
    )
    ep.status, ep.script_approved, ep.animation_mode = Status.PAUSED, True, "still"
    db.save_episode(ep)
    edited = Pipeline(config, db, None, None).edit_scene(ep.id, "s1", SceneEdit(view="profile"))
    assert edited.checkpoint == "performance_pending" and edited.status == Status.DRAFT
    assert not edited.assets_approved
    assert edited.art.scenes[0].actors[0].view == "profile"
