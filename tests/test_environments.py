import copy
import io
import json
import subprocess
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import ValidationError

from studio.api import create_app
from studio.artwork import Artwork
from studio.db import Conflict
from studio.environment_models import (
    EnvironmentBrief, EnvironmentCollect, EnvironmentQA, EnvironmentRender,
    EnvironmentApply, EnvironmentReview, EnvironmentSpecification, PhaseSubmission, EnvironmentLayerStack,
)
from studio.environments import Environments, PHASES
from studio.image_engines import CodexNativeImageEngine, RouterImageEngine
from studio.models import ArtPlan, ArtScene, Actor, EnvironmentLayer, EpisodeSpec, PartRef, SceneEdit, Script, ScriptScene
from studio.runtime import CodexRuntime
from studio.settings import ROOT
from studio.skills import skill_path


CASES = ["northern-house-2000", "vietnamese-classroom", "modern-office"]


def case(slug=CASES[0], verified=False):
    value = json.loads((ROOT / f"assets/environments/examples/{slug}.json").read_text(encoding="utf-8"))
    if verified:
        # Synthetic validation evidence only: never presented as cultural research.
        source = value["phases"]["visual-research"]["sources"][0]
        source.update(verified=True, rights="CC0", rights_url="https://example.test/fixture-license",
                      evidence="Synthetic unit-test source; not a production research assertion")
        value["phases"]["visual-research"]["claims"][0]["confidence"] = "verified"
    return value


def submit(service, id, phase, payload, version=0):
    return service.submit(id, phase, PhaseSubmission(payload=payload, expected_version=version))


def setup_design(config, db, verified=True):
    runtime = CodexRuntime(config, db)
    artwork = Artwork(config, db, runtime)
    service = Environments(config, db, runtime, artwork)
    value = case(verified=verified)
    id = value["brief"]["id"]
    service.create(EnvironmentBrief.model_validate(value["brief"]))
    for phase in list(PHASES)[:5]:
        submit(service, id, phase, value["phases"][phase])
    return service, artwork, id, value


def png():
    out = io.BytesIO()
    Image.new("RGB", (100, 180), "#abc123").save(out, format="PNG")
    return out.getvalue()


@pytest.mark.parametrize("slug", CASES)
def test_three_drafts_handoff_cache_and_honest_visual_blocker(config, db, slug):
    service = Environments(config, db)
    fixture = case(slug)
    id = fixture["brief"]["id"]
    service.create(EnvironmentBrief.model_validate(fixture["brief"]))
    for phase in PHASES:
        saved = submit(service, id, phase, fixture["phases"][phase])
        assert saved["version"] == 1 and not saved["reused"]
        reused = submit(service, id, phase, fixture["phases"][phase], 1)
        assert reused["version"] == 1 and reused["reused"]
    gate = service.gate(id)
    assert not gate["passed"] and gate["score"] is None and gate["human_review_required"]
    assert gate["repairs"][0]["phase"] == "image-generation"
    assert len(service.history(id)) == 8
    with pytest.raises(ValueError):
        service.review(id, EnvironmentReview(expected_version=1, reviewer="test", decision="approve", note="Cannot approve draft"))


def test_phase_order_versions_and_dependency_invalidation(config, db):
    service, _, id, fixture = setup_design(config, db)
    changed = copy.deepcopy(fixture["phases"]["art-direction"])
    changed["lighting"] = "Sửa nguồn sáng chính theo ảnh cửa sổ đã nghiên cứu."
    submit(service, id, "art-direction", changed, 1)
    status = {p["id"]: p for p in service.get(id)["phases"]}
    assert not status["world-building"]["stale"]
    assert status["environment-design"]["stale"] and status["prop-design"]["stale"]
    assert service.artifact(id, "environment-design", 1)["payload"] == fixture["phases"]["environment-design"]
    with pytest.raises(Conflict):
        submit(service, id, "art-direction", changed, 1)
    with pytest.raises(Conflict, match="environment-design"):
        submit(service, id, "prop-design", fixture["phases"]["prop-design"], 1)


@pytest.mark.asyncio
async def test_image_job_reuse_collect_quality_and_explicit_human_approval(config, db, monkeypatch):
    config.router_key = "unit-test-placeholder"
    service, artwork, id, fixture = setup_design(config, db)
    calls = []

    async def capable(self):
        return {"available": True, "reference_supported": True, "engine": "9router"}

    async def generate(*args):
        calls.append(1)
        return png()

    monkeypatch.setattr(RouterImageEngine, "probe", capable)
    monkeypatch.setattr(artwork, "generate", generate)
    request = EnvironmentRender(request_key="test-render-0001", asset_id="environment-bg", name="Test background",
                                camera_id="main", variant_id="day-dry")
    first = await service.enqueue_render(id, request)
    second = await service.enqueue_render(id, request)
    assert first["job"]["id"] == second["job"]["id"]
    job = artwork.claim("test-worker")
    with pytest.raises(ValueError, match="chưa hoàn tất"):
        service.collect(id, EnvironmentCollect(job_ids=[job.id], expected_version=0))
    part = await artwork.execute(job, "test-worker")
    ref = PartRef(id=part.id, version=part.version)
    foreground = EnvironmentLayer(id="foreground-fixture", role="foreground", asset=ref,
                                  z_index=70, size=(100, 180), occlusion=True)
    stack = EnvironmentLayerStack(camera_id="main", variant_id="day-dry", layers=[foreground])
    snapshot = service.collect(id, EnvironmentCollect(job_ids=[job.id], expected_version=0, layer_stacks=[stack]))
    assert snapshot["version"] == 1 and len(calls) == 1
    assert service.collect(id, EnvironmentCollect(job_ids=[job.id], expected_version=1))["reused"]
    continuity = copy.deepcopy(fixture["phases"]["visual-continuity"])
    continuity.update(visual_input_available=True, inspected_assets=[ref.model_dump()], checked_camera_ids=["main"], checked_object_ids=["door-01", "window-01", "wooden-table"])
    submit(service, id, "visual-continuity", continuity)
    scores = {key: 99 for key in ("realism", "consistency", "spatial_logic", "cultural_accuracy", "composition_lighting", "character_harmony")}
    qa = {"visual_input_available": True, "inspected_assets": [ref.model_dump()], "scores": scores,
          "issues": [{"category": "physics", "severity": "critical", "description": "Chân bàn lơ lửng trong ảnh fixture.", "evidence": "Fixture cố ý báo lỗi để kiểm tra gate.", "object_id": "wooden-table"}], "notes": []}
    submit(service, id, "visual-qa", qa)
    gate = service.gate(id)
    assert gate["score"] == 99 and not gate["passed"]
    assert gate["repairs"][0]["phase"] == "environment-design" and not gate["repairs"][0]["regenerate_all"]
    qa["issues"] = []
    submit(service, id, "visual-qa", qa, 1)
    assert service.gate(id)["passed"]
    review = EnvironmentReview(expected_version=2, reviewer="fixture human", decision="approve", note="Explicit fixture approval action")
    with pytest.raises(ValueError, match="Chưa duyệt"):
        service.review(id, review)
    with pytest.raises(ValueError, match="phê duyệt"):
        service.approved_images(PartRef(id=id))
    part.approved = True
    db.put("parts", part, part.version)
    service.review(id, review)
    assert service.approved_images(PartRef(id=id)).assets[0].asset == ref
    assert service.catalog()[0]["environment"] == {"id": id, "version": 1}
    from studio.pipeline import Pipeline
    for collection in ("parts", "characters"):
        for old in db.list(collection):
            old["approved"] = True
            db.put(collection, old, old["version"])
    episode = EpisodeSpec(id="environment-apply-fixture", idea="Fixture applies a reviewed environment", created_at=0,
        script_approved=True, video_approved=True,
        script=Script(title="Fixture", description="", hashtags=[], scenes=[ScriptScene(id="s1", narration="Test.", visual="Test staging")]),
        art=ArtPlan(scenes=[ArtScene(id="s1", background=PartRef(id="bg-room"), actors=[Actor(character=PartRef(id="an"))])]))
    db.save_episode(episode)
    updated = service.apply(id, EnvironmentApply(episode_id=episode.id, scene_id="s1", image_version=1,
        camera_id="main", variant_id="day-dry"), Pipeline(config, db, None, None))
    assert updated.art.scenes[0].environment == PartRef(id=id) and updated.art.scenes[0].background == ref
    assert updated.art.scenes[0].layers == [foreground]
    assert not updated.video_approved and updated.revision == 2
    pipeline = Pipeline(config, db, None, None)
    # Match the dashboard payload: it sends the unchanged background with actor controls.
    updated = pipeline.edit_scene(episode.id, "s1", SceneEdit(background=ref, motion="wave", expression="happy", camera="static"))
    assert updated.art.scenes[0].environment == PartRef(id=id)
    assert updated.art.scenes[0].layers == [foreground]
    service.validate_scene(updated.art.scenes[0])
    updated = pipeline.edit_scene(episode.id, "s1", SceneEdit(background=ref, layers=[foreground]))
    assert updated.art.scenes[0].environment == PartRef(id=id)
    # Explicit layer changes detach the snapshot, even when the base background stays the same.
    detached = pipeline.edit_scene(episode.id, "s1", SceneEdit(layers=[]))
    assert detached.art.scenes[0].environment is None and not detached.art.scenes[0].layers
    service.apply(id, EnvironmentApply(episode_id=episode.id, scene_id="s1", image_version=1,
                                     camera_id="main", variant_id="day-dry"), pipeline)
    changed = pipeline.edit_scene(episode.id, "s1", SceneEdit(background=PartRef(id="bg-room")))
    assert changed.art.scenes[0].environment is None and not changed.art.scenes[0].layers
    scene = ArtScene(id="s1", background=ref, actors=[Actor(character=PartRef(id="an"))], environment=PartRef(id=id), layers=[foreground])
    service.validate_scene(scene)
    scene.background = PartRef(id="bg-room")
    with pytest.raises(ValueError, match="khớp snapshot"):
        service.validate_scene(scene)
    changed_layout = copy.deepcopy(fixture["phases"]["environment-design"])
    changed_layout["objects"][0]["position_m"][1] = 0.25
    submit(service, id, "environment-design", changed_layout, 1)
    assert any(repair["category"] == "continuity" and repair["object_id"] == "door-01"
               for repair in service.gate(id)["repairs"])


@pytest.mark.asyncio
async def test_agent_cannot_publish_after_upstream_changed(config, db):
    fixture = case()
    service = Environments(config, db)
    id = fixture["brief"]["id"]
    service.create(EnvironmentBrief.model_validate(fixture["brief"]))
    submit(service, id, "visual-research", fixture["phases"]["visual-research"])

    async def run(*args, **kwargs):
        updated = copy.deepcopy(fixture["phases"]["visual-research"])
        updated["unknowns"].append("Một nguồn đã thay đổi khi agent đang chạy.")
        submit(service, id, "visual-research", updated, 1)
        from studio.environment_models import WorldBible
        return WorldBible.model_validate(fixture["phases"]["world-building"])

    service.runtime = SimpleNamespace(run=run)
    with pytest.raises(Conflict, match="Đầu vào đã thay đổi"):
        await service.run(id, "world-building", 0)
    assert "world-building" not in service.heads(id)


def test_geometry_layer_occlusion_and_unseen_qa_contracts():
    spec = case()["phases"]["environment-design"]
    spec["objects"][0]["position_m"] = [100, 100]
    with pytest.raises(ValidationError, match="footprint"):
        EnvironmentSpecification.model_validate(spec)
    with pytest.raises(ValidationError, match="occlusion"):
        EnvironmentLayer(id="front", role="foreground", asset=PartRef(id="front"), z_index=70, size=(1080, 1920))
    valid = EnvironmentLayer(id="front", role="foreground", asset=PartRef(id="front"), z_index=70, size=(1080, 1920), occlusion=True)
    assert valid.asset.version == 1
    qa = case()["phases"]["visual-qa"]
    qa["scores"] = {key: 99 for key in ("realism", "consistency", "spatial_logic", "cultural_accuracy", "composition_lighting", "character_harmony")}
    with pytest.raises(ValidationError, match="unseen"):
        EnvironmentQA.model_validate(qa)


def test_environment_prompt_preserves_background_style_separate_from_sticker_cast(config, db):
    artwork = Artwork(config, db, CodexRuntime(config, db))
    from studio.models import ArtworkRequest
    request = ArtworkRequest(request_key="environment-prop-prompt-001", asset_id="desk", name="Desk",
        kind="prop", prompt="Use the verified metric desk design and natural wood material.", tags=["environment"])
    prompt = artwork.prompt(request, "Character sticker with cream outline and three-head proportions")
    assert "semi-realistic 2D Vietnamese environment" in prompt
    assert "No decorative sticker border" in prompt
    assert "Character sticker with cream outline and three-head proportions" not in prompt


@pytest.mark.asyncio
async def test_router_probe_checks_real_model_discovery_and_native_auth(config, monkeypatch):
    assert not (await RouterImageEngine(config).probe())["available"]
    config.router_key = "test-only-placeholder"
    requests = []

    def transport(request):
        requests.append(request.url.path)
        assert request.method == "GET"
        if request.url.path.endswith("/models/image"):
            return httpx.Response(200, json={"data": [{"id": config.image_model}]})
        return httpx.Response(200, json={"capabilities": {"edit": True}})

    engine = RouterImageEngine(config, lambda **kwargs: httpx.AsyncClient(**kwargs, transport=httpx.MockTransport(transport)))
    capability = await engine.probe()
    assert capability["available"] and capability["reference_supported"] and not capability["generation_verified"]
    assert len(requests) == 2
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: SimpleNamespace(returncode=1, stdout="", stderr="Not logged in"))
    assert not (await CodexNativeImageEngine(config).probe())["available"]


@pytest.mark.parametrize("metadata,supported", [
    ({"capabilities": ["text2img", "edit", "multiImage"]}, True),
    ({"data": {"capabilities": ["text2img", "edit"]}}, True),
    ({"capabilities": ["text2img"]}, False),
    ({"capabilities": {"edit": False, "image": True}}, True),
    ({"capabilities": [None, {"edit": True}]}, False),
])
@pytest.mark.asyncio
async def test_router_reference_capabilities(config, metadata, supported):
    config.router_key = "synthetic-test-key"

    def transport(request):
        if request.url.path.endswith("/models/image"):
            return httpx.Response(200, json={"data": [{"id": config.image_model}]})
        return httpx.Response(200, json=metadata)

    engine = RouterImageEngine(config, lambda **kwargs: httpx.AsyncClient(**kwargs, transport=httpx.MockTransport(transport)))
    result = await engine.probe()
    assert result["available"] and result["reference_supported"] is supported
    assert not result["generation_verified"]


@pytest.mark.asyncio
async def test_router_probe_does_not_treat_malformed_metadata_as_verified_capability(config):
    config.router_key = "test-only-placeholder"

    def transport(request):
        if request.url.path.endswith("/models/image"):
            return httpx.Response(200, json={"data": [{"id": config.image_model}]})
        return httpx.Response(200, json=["not model capability metadata"])

    engine = RouterImageEngine(config, lambda **kwargs: httpx.AsyncClient(**kwargs, transport=httpx.MockTransport(transport)))
    assert not (await engine.probe())["available"]


def test_project_skill_resolution_and_api_handoff(config, tmp_path):
    client = TestClient(create_app(config))
    fixture = case()
    id = fixture["brief"]["id"]
    assert client.post("/api/environments", json=fixture["brief"]).status_code == 200
    assert client.post(f"/api/environments/{id}/phases/world-building", json={"payload": fixture["phases"]["world-building"], "expected_version": 0}).status_code == 409
    response = client.post(f"/api/environments/{id}/phases/visual-research", json={"payload": fixture["phases"]["visual-research"], "expected_version": 0})
    assert response.status_code == 200 and response.json()["version"] == 1
    assert client.get(f"/api/environments/{id}/phases/not-a-phase").status_code == 422
    assert all(skill_path(p["skill"]).is_file() for p in PHASES.values())
    copied = tmp_path / ".agents/skills/visual-research"
    copied.mkdir(parents=True)
    (copied / "SKILL.md").write_text(skill_path("visual-research").read_text(encoding="utf-8"), encoding="utf-8")
    assert skill_path("visual-research", root=tmp_path).is_relative_to(tmp_path)
    with pytest.raises(ValueError):
        skill_path("../../external")
