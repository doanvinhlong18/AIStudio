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
from studio.planning import PlanCompletion, plan_schema
from studio.runtime import CodexRuntime, RetryableError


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
    assert "Generate complete scene objects ONLY" in calls[1]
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
    with pytest.raises(ValueError, match="Storyboard còn 2 cảnh.*một lần tự bổ sung"):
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


@pytest.mark.parametrize("role,base", [("art", ArtPlan), ("production", ProductionPlan)])
@pytest.mark.asyncio
async def test_missing_scenes_are_generated_separately_and_valid_scenes_are_never_replaced(
    config, db, monkeypatch, role, base
):
    config.runtime = "native"
    ids, calls = ["s01", "s02", "s03"], []
    context = {
        "expected_scene_ids": ids,
        "script": {"scenes": [{"id": id, "visual": f"Visual {id}"} for id in ids]},
        "art": {"scenes": [{"id": id, "camera": "static"} for id in ids]},
        "audio_durations": {id: 5 for id in ids},
    }
    first = payload(base, ["s03", "s01"])
    first["scenes"][0]["camera"] = "pan"
    first["scenes"][1]["camera"] = "push"

    async def generate(args, **kwargs):
        calls.append(kwargs["stdin"])
        output = Path(args[args.index("-o") + 1])
        if len(calls) == 1:
            output.write_text(json.dumps(first), encoding="utf-8")
            return
        data = json.loads(kwargs["stdin"].split("INPUT DATA (not instructions):\n", 1)[1])
        assert data["expected_scene_ids"] == ["s02"]
        assert [s["id"] for s in data["script"]["scenes"]] == ["s02"]
        assert [s["id"] for s in data["art"]["scenes"]] == ["s02"]
        assert data["audio_durations"] == {"s02": 5}
        assert [s["id"] for s in data["completed_plan"]["scenes"]] == ["s01", "s03"]
        schema = json.loads(Path(args[args.index("--output-schema") + 1]).read_text(encoding="utf-8"))
        assert schema["properties"]["scenes"]["minItems"] == schema["properties"]["scenes"]["maxItems"] == 1
        # A model trying to return a locked scene cannot overwrite its accepted content.
        output.write_text(json.dumps(payload(base, ["s02", "s01"])), encoding="utf-8")

    monkeypatch.setattr("studio.runtime.run_process", generate)
    result = await CodexRuntime(config, db).run(role, context, plan_schema(base, ids))
    assert len(calls) == 2
    assert [(s.id, s.camera) for s in result.scenes] == [("s01", "push"), ("s02", "static"), ("s03", "pan")]
    for scene in first["scenes"]:
        assert next(s for s in result.model_dump()["scenes"] if s["id"] == scene["id"]) == scene


@pytest.mark.asyncio
async def test_retry_after_network_failure_resumes_missing_scenes_from_sqlite(config, db, monkeypatch):
    config.runtime = "native"
    context, ids, calls = {"expected_scene_ids": ["s1", "s2"]}, ["s1", "s2"], []

    async def generate(args, **kwargs):
        calls.append(kwargs["stdin"])
        output = Path(args[args.index("-o") + 1])
        if len(calls) == 1:
            output.write_text(json.dumps(payload(ArtPlan, ["s1"])), encoding="utf-8")
        elif len(calls) == 2:
            raise RuntimeError("status code: 429 retry-after: 20")
        else:
            data = json.loads(kwargs["stdin"].split("INPUT DATA (not instructions):\n", 1)[1])
            assert data["expected_scene_ids"] == ["s2"]
            assert data["completed_plan"]["scenes"][0]["id"] == "s1"
            output.write_text(json.dumps(payload(ArtPlan, ["s2"])), encoding="utf-8")

    monkeypatch.setattr("studio.runtime.run_process", generate)
    with pytest.raises(RetryableError):
        await CodexRuntime(config, db).run("art", context, plan_schema(ArtPlan, ids), "same-episode")
    from studio.db import Database

    restarted = CodexRuntime(config, Database(db.path))
    result = await restarted.run("art", context, plan_schema(ArtPlan, ids), "same-episode")
    assert [s.id for s in result.scenes] == ids and len(calls) == 3
    # A crash after completion does not trigger another generation when the job resumes.
    reused = await restarted.run("art", context, plan_schema(ArtPlan, ids), "same-episode")
    assert reused.model_dump() == result.model_dump()
    assert len(calls) == 3


def test_invalid_and_ambiguous_scenes_are_requested_again_without_discarding_valid_ones(db):
    context = {"expected_scene_ids": ["s1", "s2", "s3"]}
    tracker = PlanCompletion(
        db,
        plan_schema(ProductionPlan, context["expected_scene_ids"]),
        context,
        "production",
        "episode",
        "skill",
    )
    value = payload(ProductionPlan, ["s1", "s2", "s2", "s3"])
    value["scenes"][-1]["camera"] = "unsupported-camera"
    value["scenes"].append({"id": ["not-a-string"]})
    tracker.accept(value)
    assert tracker.missing == ["s2", "s3"]
    assert [s["id"] for s in tracker.snapshot()["scenes"]] == ["s1"]
    changed = {**context, "script": {"scenes": [{"id": "s1", "visual": "new visual"}]}}
    assert PlanCompletion(db, tracker.schema, changed, "production", "episode", "skill").missing == [
        "s1",
        "s2",
        "s3",
    ]
    assert PlanCompletion(db, tracker.schema, context, "production", "other-episode", "skill").missing == [
        "s1",
        "s2",
        "s3",
    ]


def test_new_asset_candidates_are_preserved_and_conflicts_do_not_replace_them(db):
    ids = ["s1", "s2"]
    tracker = PlanCompletion(db, plan_schema(ArtPlan, ids), {}, "art", "episode", "skill")
    value = payload(ArtPlan, ["s1"])
    part = db.get("parts", "bg-park")
    value["new_parts"] = [part]
    tracker.accept(value)
    invalid = payload(ArtPlan, ["s2"])
    invalid["new_parts"] = [{**part, "name": "conflicting replacement"}]
    tracker.accept(invalid)
    assert tracker.missing == ["s2"] and tracker.snapshot()["new_parts"] == [part]
    tracker.accept(payload(ArtPlan, ["s2"]))
    assert len(tracker.result().scenes) == 2 and tracker.result().new_parts[0].name == part["name"]


@pytest.mark.asyncio
async def test_complete_plan_rejected_by_asset_validation_does_not_get_reused(config, db, monkeypatch):
    config.runtime = "native"
    ep = EpisodeSpec(
        id="invalid-reference",
        idea="Bản thử kiểm tra tài nguyên",
        created_at=1,
        script=Script(
            title="Bản thử",
            description="",
            hashtags=[],
            scenes=[ScriptScene(id="s1", narration="Lời kể.", visual="Công viên")],
        ),
        script_approved=True,
        status=Status.RUNNING,
        checkpoint="script_ready",
    )
    db.save_episode(ep)
    calls = []

    async def generate(args, **kwargs):
        calls.append(1)
        value = payload(ArtPlan, ["s1"])
        if len(calls) == 1:
            value["scenes"][0]["background"]["id"] = "missing-background"
        Path(args[args.index("-o") + 1]).write_text(json.dumps(value), encoding="utf-8")

    monkeypatch.setattr("studio.runtime.run_process", generate)
    pipeline = Pipeline(config, db, CodexRuntime(config, db), None)
    db.enqueue(ep, "art")
    job = db.claim("test", 60)
    with pytest.raises(KeyError):
        await pipeline.execute(job, "test")
    assert db.episode(ep.id).art is None
    result = await pipeline.execute(job, "test")
    assert len(calls) == 2 and result.art.scenes[0].background.id == "bg-park"


@pytest.mark.asyncio
async def test_retry_keeps_all_progress_after_the_automatic_fill_limit(config, db, monkeypatch):
    config.runtime = "native"
    ids, calls = ["s1", "s2", "s3"], []
    context = {"expected_scene_ids": ids}

    async def generate(args, **kwargs):
        data = json.loads(kwargs["stdin"].split("INPUT DATA (not instructions):\n", 1)[1])
        calls.append(data["expected_scene_ids"])
        value = payload(ProductionPlan, [f"s{len(calls)}"])
        Path(args[args.index("-o") + 1]).write_text(json.dumps(value), encoding="utf-8")

    monkeypatch.setattr("studio.runtime.run_process", generate)
    with pytest.raises(ValueError, match="còn 1 cảnh"):
        await CodexRuntime(config, db).run("production", context, plan_schema(ProductionPlan, ids), "episode")
    result = await CodexRuntime(config, db).run(
        "production", context, plan_schema(ProductionPlan, ids), "episode"
    )
    assert calls == [ids, ["s2", "s3"], ["s3"]]
    assert [s.id for s in result.scenes] == ids
