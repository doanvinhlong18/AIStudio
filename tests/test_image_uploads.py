import base64
import hashlib
import io
import json

import httpx
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from studio.api import create_app
from studio.artwork import png_bytes
from studio.models import ArtworkRequest, CharacterDesignRequest


def raster(format="PNG", color="#557799"):
    out = io.BytesIO()
    image = Image.new("RGB", (120, 180), color)
    image.save(out, format=format)
    return out.getvalue()


def send_upload(client, raw):
    return client.post("/api/artwork/uploads", json={"image_base64": base64.b64encode(raw).decode()})


def background(upload=None, **changes):
    return {"request_key": "uploaded-background-001", "asset_id": "uploaded-room", "name": "Phòng từ ảnh",
            "kind": "background", "prompt": "Giữ bố cục, đổi ánh sáng sang buổi chiều.",
            "reference_upload": upload, **changes}


@pytest.mark.parametrize("format", ["PNG", "JPEG", "WEBP"])
def test_upload_normalizes_preview_without_publishing_or_model_calls(config, format):
    app = create_app(config)
    client = TestClient(app)
    before = {key: len(app.state.db.list(key, True)) for key in ("parts", "characters")}
    upload = send_upload(client, raster(format))
    assert upload.status_code == 200
    body = upload.json()
    assert body["width"] == 120 and body["height"] == 180
    preview = client.get(body["url"])
    assert preview.status_code == 200 and preview.headers["content-type"] == "image/png"
    assert hashlib.sha256(preview.content).hexdigest() == body["id"]
    assert send_upload(client, raster(format)).json()["id"] == body["id"]
    assert before == {key: len(app.state.db.list(key, True)) for key in before}
    assert not app.state.artwork.list()


def test_invalid_or_oversized_upload_does_not_create_jobs(config):
    app = create_app(config)
    client = TestClient(app)
    assert client.post("/api/artwork/uploads", json={"image_base64": "not-valid-base64!"}).status_code == 400
    assert send_upload(client, b"not a raster image").status_code == 400
    assert send_upload(client, b"<svg><script>bad</script></svg>").status_code == 400
    out = io.BytesIO()
    Image.new("RGB", (8193, 1)).save(out, format="PNG")
    assert send_upload(client, out.getvalue()).status_code == 400
    assert client.get("/api/artwork/uploads/not-a-hash").status_code == 400
    assert client.get("/api/artwork/uploads/" + "a" * 64).status_code == 404
    assert not app.state.artwork.list()


@pytest.mark.asyncio
@pytest.mark.parametrize("character", [False, True])
async def test_uploaded_reference_reaches_provider_and_is_snapshotted(config, monkeypatch, character):
    config.router_key = "test-router-only"
    app = create_app(config)
    client, art = TestClient(app), app.state.artwork
    original = raster()
    upload = send_upload(client, original).json()
    if character:
        body = {"request_key": "uploaded-character-001", "description": "Giữ gương mặt và trang phục, đổi sang nét minh họa.",
                "reference_upload": upload["id"], "reference_mode": "identity", "count": 2}
        result = client.post("/api/artwork/character-designs", json=body)
        assert result.status_code == 200
        job = art.get(result.json()["drafts"][0]["id"])
        assert len(result.json()["drafts"]) == 2
        assert all(j["request"]["reference_upload"] == upload["id"] for j in result.json()["drafts"])
    else:
        result = client.post("/api/artwork/jobs", json=background(upload["id"]))
        assert result.status_code == 200
        job = art.get(result.json()["id"])
    snapshot = art.folder(job.id) / "reference.png"
    assert hashlib.sha256(snapshot.read_bytes()).hexdigest() == upload["id"]
    # Queued work uses the immutable job snapshot even if the source upload disappears.
    art.uploaded_path(upload["id"]).unlink()
    calls = []

    def transport(request):
        body = json.loads(request.content)
        calls.append(body)
        assert base64.b64decode(body["image"].split(",")[1]) == png_bytes(original)
        assert body["size"] == "auto"
        if character:
            assert "Preserve the visible face" in body["prompt"]
        else:
            assert "architectural layout" in body["prompt"]
        return httpx.Response(200, content=raster(color="#998866"), headers={"content-type": "image/png"})

    factory = httpx.AsyncClient
    monkeypatch.setattr("studio.artwork.httpx.AsyncClient", lambda **kwargs: factory(**kwargs, transport=httpx.MockTransport(transport)))
    assert await art.generate(job, config.image_model, "test-style")
    assert len(calls) == 1
    snapshot.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="xác minh"):
        await art.generate(job, config.image_model, "test-style")
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_direct_background_import_uses_uploaded_pixels_offline_and_stays_unapproved(config, monkeypatch):
    config.router_key = ""
    config.r2_auto_upload = True
    app = create_app(config)
    client, art = TestClient(app), app.state.artwork
    original = raster()
    upload = send_upload(client, original).json()

    async def forbidden(*args):
        pytest.fail("Direct import must never invoke image generation")

    monkeypatch.setattr(art, "generate", forbidden)
    response = client.post("/api/artwork/import-upload", json={**background(), "upload_id": upload["id"]})
    assert response.status_code == 200
    part = await art.execute(art.claim("test"), "test")
    assert not part.approved
    assert (config.data_dir / part.image.path).read_bytes() == png_bytes(original)
    assert client.post("/api/artwork/import-upload", json={**background(), "upload_id": upload["id"]}).json()["id"] == response.json()["id"]
    with app.state.db.connect() as c:
        manifest = json.loads(c.execute("SELECT payload FROM r2_uploads WHERE key LIKE 'manifests/parts/%'").fetchone()[0])
    assert manifest["body"]["image"]["path"] == part.image.path


@pytest.mark.asyncio
async def test_import_character_picture_creates_one_candidate_then_selected_character_without_ai(config, monkeypatch):
    config.router_key = ""
    app = create_app(config)
    client, art = TestClient(app), app.state.artwork
    original_characters = len(app.state.db.list("characters"))
    monkeypatch.setattr(art, "status", lambda: {"installed": True})
    upload = send_upload(client, raster()).json()

    async def forbidden(*args):
        pytest.fail("Direct image import and selection must never invoke a model")

    async def cutout(args, **kwargs):
        image = Image.new("RGBA", (120, 180))
        ImageDraw.Draw(image).ellipse((35, 20, 85, 160), fill="#557799")
        image.save(args[args.index("--out") + 1])

    monkeypatch.setattr(art, "generate", forbidden)
    monkeypatch.setattr("studio.artwork.run_process", cutout)
    body = {"request_key": "direct-character-import", "description": "Dùng ảnh này làm nhân vật mới.", "name": "Nhân vật từ ảnh",
            "count": 1, "reference_upload": upload["id"], "source_mode": "import"}
    response = client.post("/api/artwork/character-designs", json=body)
    assert response.status_code == 200
    group = response.json()
    assert len(group["drafts"]) == 1 and group["source_url"] == upload["url"]
    await art.execute(art.claim("draft"), "draft")
    assert len(app.state.db.list("characters")) == original_characters
    selected = client.post(f"/api/artwork/character-designs/{group['id']}/select", json={"job_id": group["drafts"][0]["id"]})
    assert selected.status_code == 200
    part = await art.execute(art.claim("selected"), "selected")
    assert not part.approved and len(app.state.db.list("characters")) == original_characters + 1
    assert not app.state.db.get("characters", part.sprite.character.id)["approved"]


def test_upload_reference_contract_and_idempotency(config):
    app = create_app(config)
    app.state.artwork.cfg.router_key = "test-only-key"
    client = TestClient(app)
    first, other = [send_upload(client, raster(color=color)).json() for color in ("#557799", "#998866")]
    request = background(first["id"])
    assert client.post("/api/artwork/jobs", json=request).status_code == 200
    assert client.post("/api/artwork/jobs", json={**request, "reference_upload": other["id"]}).status_code == 409
    for model, data in (
        (ArtworkRequest, {**request, "reference": {"id": "part", "version": 1}}),
        (ArtworkRequest, {**request, "reference_upload": "../../.env"}),
        (CharacterDesignRequest, {"request_key": "bad-import-001", "description": "Test character upload", "count": 3,
                                  "source_mode": "import", "reference_upload": first["id"]}),
        (CharacterDesignRequest, {"request_key": "bad-import-001", "description": "Test character upload", "count": 1,
                                  "source_mode": "import"}),
    ):
        with pytest.raises(ValueError):
            model.model_validate(data)
