import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from studio.models import (
    Actor,
    ArtPlan,
    ArtScene,
    EpisodeSpec,
    PartRef,
    ProductionPlan,
    ProductionScene,
    Script,
    ScriptScene,
    Status,
)
from studio.pipeline import Pipeline
from studio.planning import plan_schema
from studio.runtime import CodexRuntime


def payload(base, ids):
    if base is ArtPlan:
        return ArtPlan(
            scenes=[
                ArtScene(id=id, background=PartRef(id="bg-park"), actors=[Actor(character=PartRef(id="an"))])
                for id in ids
            ]
        ).model_dump()
    return ProductionPlan(
        scenes=[ProductionScene(id=id, camera="static", transition="cut") for id in ids]
    ).model_dump()


@pytest.mark.parametrize("base", [ArtPlan, ProductionPlan])
def test_plan_schema_rejects_empty_missing_duplicate_extra_and_unknown_scenes(base):
    ids = [f"s{i:02}" for i in range(1, 13)]
    schema = plan_schema(base, ids)
    valid = payload(base, ids)
    assert [s.id for s in schema.model_validate(valid).scenes] == ids
    for invalid_ids in ([], ids[:-1], ids + ["s13"], [ids[0]] * 12, ids[:-1] + ["unknown"]):
        invalid = {
            **valid,
            "scenes": [
                valid["scenes"][ids.index(id)] if id in ids else {**valid["scenes"][0], "id": id}
                for id in invalid_ids
            ],
        }
        with pytest.raises(ValidationError):
            schema.model_validate(invalid)
    document = schema.model_json_schema()
    assert document["properties"]["scenes"]["minItems"] == document["properties"]["scenes"]["maxItems"] == 12
    scene_ref = document["properties"]["scenes"]["items"]["$ref"].split("/")[-1]
    assert document["$defs"][scene_ref]["properties"]["id"]["enum"] == ids
    with pytest.raises(ValidationError):
        base.model_validate({**valid, "scenes": []})


def test_reordered_scenes_are_matched_by_id_without_reassigning_content():
    value = payload(ProductionPlan, ["s2", "s1"])
    value["scenes"][0]["camera"] = "pan"
    value["scenes"][1]["camera"] = "push"
    result = plan_schema(ProductionPlan, ["s1", "s2"]).model_validate(value)
    assert [(s.id, s.camera) for s in result.scenes] == [("s1", "push"), ("s2", "pan")]


@pytest.mark.asyncio
@pytest.mark.parametrize("role,base", [("art", ArtPlan), ("production", ProductionPlan)])
async def test_runtime_repairs_an_empty_plan_once_before_accepting_it(config, db, monkeypatch, role, base):
    config.runtime = "native"
    calls, ids = [], ["s01", "s02"]

    async def generate(args, **kwargs):
        calls.append(kwargs["stdin"])
        schema = json.loads(Path(args[args.index("--output-schema") + 1]).read_text(encoding="utf-8"))
        assert schema["properties"]["scenes"]["minItems"] == 2
        value = payload(base, ids)
        if len(calls) == 1:
            value["scenes"] = []
        Path(args[args.index("-o") + 1]).write_text(json.dumps(value), encoding="utf-8")

    monkeypatch.setattr("studio.runtime.run_process", generate)
    result = await CodexRuntime(config, db).run(role, {"expected_scene_ids": ids}, plan_schema(base, ids))
    assert [s.id for s in result.scenes] == ids and len(calls) == 2
    assert "failed schema validation" in calls[1]
    assert not db.list("episodes") and not db.jobs()


@pytest.mark.asyncio
async def test_repeated_invalid_output_stops_after_one_repair_with_an_actionable_error(
    config, db, monkeypatch
):
    config.runtime = "native"
    calls = []

    async def generate(args, **kwargs):
        calls.append(1)
        Path(args[args.index("-o") + 1]).write_text(
            '{"scenes":[],"new_parts":[],"new_characters":[]}', encoding="utf-8"
        )

    monkeypatch.setattr("studio.runtime.run_process", generate)
    with pytest.raises(ValueError, match="Storyboard chưa khớp 2 cảnh.*một lần tự sửa"):
        await CodexRuntime(config, db).run(
            "art", {"expected_scene_ids": ["s1", "s2"]}, plan_schema(ArtPlan, ["s1", "s2"])
        )
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_partial_storyboard_uses_only_requested_ids_and_preserves_approved_content(config, db):
    original = payload(ArtPlan, ["s1", "s2", "s3"])
    ep = EpisodeSpec(
        id="partial-plan",
        idea="Sửa một cảnh",
        created_at=1,
        script=Script(
            title="Bản thử",
            description="",
            hashtags=[],
            scenes=[
                ScriptScene(id=id, narration="Lời kể đã duyệt.", visual="Công viên")
                for id in ["s1", "s2", "s3"]
            ],
        ),
        art=ArtPlan.model_validate(original),
        script_approved=True,
        dirty_scenes=["s2"],
        checkpoint="script_ready",
        status=Status.RUNNING,
    )
    db.save_episode(ep)

    class Runtime:
        async def run(self, role, context, schema, *args):
            assert role == "art" and context["expected_scene_ids"] == ["s2"]
            assert [s["id"] for s in context["script"]["scenes"]] == ["s2"]
            value = payload(ArtPlan, ["s2"])
            value["scenes"][0]["camera"] = "pan"
            return schema.model_validate(value)

    pipeline = Pipeline(config, db, Runtime(), None)
    job = db.enqueue(ep, "art")
    job = db.claim("test", 60)
    result = await pipeline.execute(job, "test")
    assert result.script == ep.script and result.script_approved
    assert result.art.scenes[0].model_dump() == original["scenes"][0]
    assert result.art.scenes[2].model_dump() == original["scenes"][2]
    assert result.art.scenes[1].camera == "pan"
