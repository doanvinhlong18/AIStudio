import copy
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from studio.automatic_models import AutomaticAssetPlan, EnvironmentTask
from studio.automatic_assets import AutomaticAssets
from studio.assets import digest
from studio.continuity import (
    bind_locations,
    located_script_schema,
    location_asset_schema,
    location_context,
    location_issues,
)
from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    EnvironmentLayer,
    EpisodeSpec,
    PartRef,
    SceneEdit,
    ScenePreview,
    Script,
    ScriptScene,
    Status,
    StoryRole,
)
from studio.pipeline import Pipeline
from studio.story_cast import locked_script_schema


def script():
    return Script(
        title="Cuộc trò chuyện",
        description="",
        hashtags=[],
        scenes=[
            ScriptScene(id=id, location_id=location, narration="Lời kể giữ nguyên.", visual="Mô tả cảnh")
            for id, location in (
                ("s1", "yard-day"),
                ("s2", "yard-day"),
                ("s3", "palace-night"),
                ("s4", "yard-day"),
            )
        ],
    )


def art():
    return ArtPlan(
        scenes=[
            ArtScene(id=id, background=PartRef(id=bg), actors=[Actor(character=PartRef(id="an"))])
            for id, bg in (("s1", "bg-park"), ("s2", "bg-room"), ("s3", "bg-room"), ("s4", "bg-room"))
        ]
    )


def test_same_setting_and_return_reuse_exact_version_snapshot_and_layers():
    plan = art()
    anchor = plan.scenes[0]
    anchor.background.version = 2
    anchor.environment = PartRef(id="reviewed-yard", version=3)
    anchor.layers = [
        EnvironmentLayer(
            id="rear",
            role="far-background",
            asset=PartRef(id="trees"),
            z_index=0,
            size=(1080, 1920),
        )
    ]
    plan.scenes[1].camera = "push"
    plan.scenes[1].props = [PartRef(id="basket")]
    before = copy.deepcopy(plan.scenes[1].actors)
    night = plan.scenes[2].model_dump()
    assert bind_locations(script(), plan) == ["s2", "s4"]
    for index in (1, 3):
        assert plan.scenes[index].background == anchor.background
        assert plan.scenes[index].environment == anchor.environment
        assert plan.scenes[index].layers == anchor.layers
        assert plan.scenes[index].layers is not anchor.layers
    assert plan.scenes[1].camera == "push" and plan.scenes[1].props == [PartRef(id="basket")]
    assert plan.scenes[1].actors == before and plan.scenes[2].model_dump() == night
    assert not location_issues(script(), plan)


def test_partial_repair_anchors_to_unedited_scenes_even_when_edited_scene_is_first():
    plan = art()
    for scene in (plan.scenes[1], plan.scenes[3]):
        scene.background = PartRef(id="approved-yard", version=4)
    frozen = [s.model_dump() for s in plan.scenes[1:]]
    context = location_context(script(), plan, ["s2", "s3", "s4"])
    assert context[0]["scene_ids"] == ["s1", "s2", "s4"]
    assert context[0]["locked_setting"]["background"] == {"id": "approved-yard", "version": 4}
    assert bind_locations(script(), plan, mutable_ids=["s1"]) == ["s1"]
    assert plan.scenes[0].background == PartRef(id="approved-yard", version=4)
    assert [s.model_dump() for s in plan.scenes[1:]] == frozen


def test_legacy_scripts_stay_untouched_and_audit_catches_drift_in_annotated_scripts():
    plan, source = art(), script()
    assert location_issues(source, plan)
    for scene in source.scenes:
        scene.location_id = None
    original = plan.model_dump()
    assert bind_locations(source, plan) == []
    assert plan.model_dump() == original and not location_issues(source, plan)


def test_new_script_requires_locations_and_preserves_locked_cast_validation():
    source = script().model_dump()
    schema = located_script_schema(Script)
    assert schema.model_validate(source).scenes[0].location_id == "yard-day"
    for invalid in (None, "", "contains spaces"):
        source["scenes"][0]["location_id"] = invalid
        with pytest.raises(ValidationError):
            schema.model_validate(source)
    source = script().model_dump()
    source["scenes"][0].pop("location_id")
    with pytest.raises(ValidationError):
        schema.model_validate(source)
    assert Script.model_validate(source).scenes[0].location_id is None
    cast = [StoryRole(name="Vua", character=PartRef(id="king"))]
    bound = located_script_schema(locked_script_schema(cast))
    with pytest.raises(ValidationError, match="Giữ đúng"):
        bound.model_validate(script().model_dump())


def test_background_generation_groups_dialogue_replies_in_one_task():
    def task(key, ids):
        return EnvironmentTask(
            key=key,
            name=key,
            brief="Sân làng cổ tích cách điệu",
            region="Việt Nam",
            period="Cổ tích",
            research_queries=["Vietnam village"],
            scene_ids=ids,
        )

    schema = location_asset_schema(script(), AutomaticAssetPlan)
    wrong = AutomaticAssetPlan(environments=[task("yard", ["s1"]), task("reply", ["s2"])])
    with pytest.raises(ValidationError, match="yard-day"):
        schema.model_validate(wrong.model_dump())
    valid = AutomaticAssetPlan(environments=[task("yard", ["s1", "s2", "s4"]), task("night", ["s3"])])
    assert len(schema.model_validate(valid.model_dump()).environments) == 2


def test_existing_asset_preparation_keeps_its_recovery_key(config, db):
    source = script()
    for scene in source.scenes:
        scene.location_id = None
    ep = EpisodeSpec(id="legacy", idea="Fixture", created_at=0, script=source)
    old_script = source.model_dump()
    for scene in old_script["scenes"]:
        scene.pop("location_id")
        scene.pop("speech")
    expected = "automatic-assets:" + digest(
        {
            "episode": ep.id,
            "script": old_script,
            "qa": None,
            "style": db.get("series", "main")["style"],
        }
    )
    service = AutomaticAssets(config, db, None)
    assert service.key(ep) == expected
    ep.script.scenes[0].location_id = "yard-day"
    assert service.key(ep) != expected


def episode(db):
    for collection in ("parts", "characters"):
        for value in db.list(collection):
            value["approved"] = True  # Isolated fixtures only.
            db.put(collection, value, value["version"])
    plan = art()
    bind_locations(script(), plan)
    ep = EpisodeSpec(
        id="continuity",
        idea="Fixture",
        created_at=0,
        script=script(),
        art=plan,
        status=Status.RUNNING,
        checkpoint="script_ready",
        script_approved=True,
        assets_approved=True,
        dirty_scenes=["s1"],
    )
    ep.scene_previews = {
        s.id: ScenePreview(
            scene_id=s.id,
            source_key="a" * 64,
            path=f"artifacts/{s.id}.mp4",
            sha256="b" * 64,
            duration=4,
            approved=True,
        )
        for s in ep.script.scenes
    }
    db.save_episode(ep)
    return ep


@pytest.mark.asyncio
async def test_pipeline_reuses_locked_background_before_asset_validation(config, db):
    ep = episode(db)
    frozen = [s.model_dump() for s in ep.art.scenes[1:]]

    class Runtime:
        async def run(self, role, context, schema, *args):
            assert role == "art" and context["expected_scene_ids"] == ["s1"]
            assert context["location_continuity"][0]["locked_setting"]["background"]["id"] == "bg-park"
            # Wrong/missing background must not leak into the partial repair.
            return schema.model_validate(
                ArtPlan(
                    scenes=[
                        ArtScene(
                            id="s1",
                            background=PartRef(id="invented-room"),
                            actors=[Actor(character=PartRef(id="an"))],
                        )
                    ]
                ).model_dump()
            )

    result = await Pipeline(config, db, Runtime(), None).execute(
        SimpleNamespace(episode_id=ep.id, revision=ep.revision, stage="art")
    )
    assert result.art.scenes[0].background == PartRef(id="bg-park")
    assert [s.model_dump() for s in result.art.scenes[1:]] == frozen
    assert result.script == ep.script and result.script_approved
    assert result.scene_previews["s2"].approved and result.scene_previews["s3"].approved


def test_manual_setting_change_invalidates_only_shared_location_clips(config, db):
    ep = episode(db)
    ep.status = Status.PAUSED
    ep.dirty_scenes = []
    db.save_episode(ep)
    old_asset = db.get("parts", "bg-park")
    changed = Pipeline(config, db, None, None).edit_scene(
        ep.id, "s2", SceneEdit(background=PartRef(id="bg-office"))
    )
    assert [s.background.id for s in changed.art.scenes] == ["bg-office", "bg-office", "bg-room", "bg-office"]
    assert list(changed.scene_previews) == ["s3"] and changed.scene_previews["s3"].approved
    assert changed.script_approved and not changed.video_approved
    assert db.get("parts", "bg-park") == old_asset


def test_explicit_new_location_requires_script_review_and_preserves_other_scenes(config, db):
    ep = episode(db)
    ep.status = Status.PAUSED
    ep.dirty_scenes = []
    db.save_episode(ep)
    updated = Pipeline(config, db, None, None).edit_scene(
        ep.id,
        "s2",
        SceneEdit(location_id="pond-day", visual="Đi đến bờ ao sau cuộc trò chuyện"),
    )
    assert [s.location_id for s in updated.script.scenes] == [
        "yard-day",
        "pond-day",
        "palace-night",
        "yard-day",
    ]
    assert updated.dirty_scenes == ["s2"] and not updated.script_approved and not updated.assets_approved
    assert updated.status == Status.DRAFT and updated.checkpoint == "draft"
    assert set(updated.scene_previews) == {"s1", "s3", "s4"}
    assert updated.art == ep.art  # Artwork is rebuilt after the explicit script review.
