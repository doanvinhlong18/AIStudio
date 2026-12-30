import hashlib
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from studio.api import create_app
from studio.artwork import Artwork
from studio.character_designs import CharacterDesigns
from studio.db import Conflict
from studio.models import ArtworkRequest, CharacterDesignRequest, ChooseCharacterDesign
from studio.runtime import CodexRuntime


def picture(color):
    image = Image.new("RGB", (120, 180), "#ff00ff")
    ImageDraw.Draw(image).ellipse((35, 15, 85, 150), fill=color)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


@pytest.fixture
def designs(config, db, monkeypatch):
    config.router_key = "test-key"
    art = Artwork(config, db, CodexRuntime(config, db))
    monkeypatch.setattr(art, "status", lambda: {"installed": False})

    async def generate(job, *args):
        return picture(["#665533", "#448877", "#665588", "#887744"][int(job.request.request_key[-1])])

    monkeypatch.setattr(art, "generate", generate)
    return CharacterDesigns(db, art)


def brief(**kwargs):
    return CharacterDesignRequest(request_key="character-design-test-001",
        description="Cô giáo 30 tuổi, mặt tròn, tóc ngang vai, áo dài xanh, tính cách kiên nhẫn.", **kwargs)


async def finish_drafts(designs):
    while job := designs.artwork.claim("test"):
        await designs.artwork.execute(job, "test")


@pytest.mark.asyncio
async def test_description_drafts_need_no_existing_character_or_cutout_and_never_publish(designs):
    with designs.db.connect() as c:
        c.execute("DELETE FROM documents WHERE collection='characters'")
    old_parts = len(designs.db.list("parts", True))
    group = designs.create(brief())
    assert group["count"] == len(group["drafts"]) == 3
    assert all(j.request.character_draft and not j.request.reference and not j.request.sprite for j in group["drafts"])
    assert len({j.request.prompt for j in group["drafts"]}) == 3
    assert all("Cô giáo 30 tuổi" in j.request.prompt for j in group["drafts"])
    await finish_drafts(designs)
    assert not designs.db.list("characters")
    assert len(designs.db.list("parts", True)) == old_parts
    group = designs.get(group["id"])
    assert all(j.state == "completed" and j.result is None for j in group["drafts"])
    assert len({hashlib.sha256((designs.artwork.folder(j.id) / "original.png").read_bytes()).hexdigest()
                for j in group["drafts"]}) == 3
    assert CharacterDesigns(designs.db, designs.artwork).get(group["id"])["drafts"] == group["drafts"]


@pytest.mark.asyncio
async def test_selection_reuses_exact_pixels_and_publishes_only_one_unapproved_character(designs, monkeypatch):
    original_characters = len(designs.db.list("characters"))
    group = designs.create(brief(name="Cô Mai"))
    await finish_drafts(designs)
    chosen = group["drafts"][1]
    with pytest.raises(ValueError, match="tách nền"):
        designs.select(group["id"], chosen.id)
    assert designs.get(group["id"])["chosen"] is None
    monkeypatch.setattr(designs.artwork, "status", lambda: {"installed": True})
    group = designs.select(group["id"], chosen.id)
    published = group["publication"]
    with Image.open(designs.artwork.folder(chosen.id) / "original.png") as draft, Image.open(designs.artwork.folder(published.id) / "original.png") as saved:
        assert draft.size == saved.size and draft.convert("RGBA").tobytes() == saved.convert("RGBA").tobytes()

    async def unexpected_generation(*args):
        pytest.fail("Selecting a draft must never call the image model again")

    async def cutout(args, **kwargs):
        image = Image.new("RGBA", (120, 180))
        ImageDraw.Draw(image).ellipse((35, 15, 85, 150), fill="#448877")
        image.save(args[args.index("--out") + 1])

    monkeypatch.setattr(designs.artwork, "generate", unexpected_generation)
    monkeypatch.setattr("studio.artwork.run_process", cutout)
    assert designs.select(group["id"], chosen.id)["publication"].id == published.id
    with pytest.raises(Conflict):
        designs.select(group["id"], group["drafts"][0].id)
    result = await designs.artwork.execute(designs.artwork.claim("publish"), "publish")
    assert not result.approved
    assert len(designs.db.list("characters")) == original_characters + 1
    character = designs.db.get("characters", f"character-{group['id']}")
    assert character["name"] == "Cô Mai" and not character["approved"]
    approval = designs.approval(group["id"])
    assert approval.job_ids == [published.id] and approval.assets[0].id == result.id


def test_request_idempotency_and_partial_preparation_recovery(designs, monkeypatch):
    enqueue = designs.artwork.enqueue
    calls = 0

    def interrupted(request):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError("temporary preparation failure")
        return enqueue(request)

    monkeypatch.setattr(designs.artwork, "enqueue", interrupted)
    with pytest.raises(ValueError):
        designs.create(brief())
    assert len(designs.list()[0]["drafts"]) == 1
    monkeypatch.setattr(designs.artwork, "enqueue", enqueue)
    group = designs.create(brief())
    assert len(group["drafts"]) == 3
    series = designs.db.get("series", "main")
    series["style"] = "changed after preparation"
    designs.db.put("series", series)
    assert designs.create(brief())["drafts"] == group["drafts"]
    with pytest.raises(Conflict):
        designs.create(brief(name="Changed"))


@pytest.mark.asyncio
async def test_wrong_group_and_unfinished_drafts_cannot_be_selected(designs):
    first = designs.create(brief(count=1))
    second = designs.create(brief().model_copy(update={"request_key": "other-design-test-001", "count": 1}))
    with pytest.raises(ValueError):
        designs.select(first["id"], first["drafts"][0].id)
    await finish_drafts(designs)
    with pytest.raises(ValueError):
        designs.select(first["id"], second["drafts"][0].id)
    with pytest.raises(ValueError):
        designs.approval(first["id"])


@pytest.mark.asyncio
async def test_api_explicit_approval_and_r2_metadata(config, monkeypatch):
    config.router_key = "test-key"
    config.r2_auto_upload = True
    app = create_app(config)
    client, art, designs = TestClient(app), app.state.artwork, app.state.character_designs
    monkeypatch.setattr(art, "status", lambda: {"installed": True})

    async def generate(*args):
        return picture("#665533")

    async def cutout(args, **kwargs):
        image = Image.new("RGBA", (120, 180))
        ImageDraw.Draw(image).ellipse((35, 15, 85, 150), fill="#665533")
        image.save(args[args.index("--out") + 1])

    monkeypatch.setattr(art, "generate", generate)
    monkeypatch.setattr("studio.artwork.run_process", cutout)
    response = client.post("/api/artwork/character-designs", json=brief(count=1).model_dump())
    assert response.status_code == 200
    id = response.json()["id"]
    await finish_drafts(designs)
    candidate = designs.get(id)["drafts"][0]
    assert client.get(f"/api/artwork/jobs/{candidate.id}/source").status_code == 200
    assert client.post(f"/api/artwork/character-designs/{id}/approve", json={}).status_code == 400
    assert client.post(f"/api/artwork/character-designs/{id}/select", json={"job_id": candidate.id}).status_code == 200
    await finish_drafts(designs)
    assert not designs.get(id)["approved"]
    result = client.post(f"/api/artwork/character-designs/{id}/approve", json={})
    assert result.status_code == 200 and result.json()["approved"]
    with designs.db.connect() as c:
        manifests = [json.loads(r[0]) for r in c.execute("SELECT payload FROM r2_uploads WHERE payload IS NOT NULL")]
    assert any(m["kind"] == "characters" and m["body"]["id"] == f"character-{id}" and m["body"]["approved"] for m in manifests)


def test_design_contract_rejects_invalid_input():
    for data in ({"count": 0}, {"count": 5}, {"description": "    "}):
        with pytest.raises(ValueError):
            CharacterDesignRequest.model_validate({**brief().model_dump(), **data})
    with pytest.raises(ValueError):
        ChooseCharacterDesign(job_id="../outside")
    with pytest.raises(ValueError):
        ArtworkRequest(request_key="invalid-concept", asset_id="invalid", name="Invalid", kind="background",
                       prompt="A background scene", character_draft=True)
