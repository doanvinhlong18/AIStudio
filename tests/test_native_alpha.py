"""Transparent source pixels must survive without being keyed a second time."""

import io

import pytest
from PIL import Image, ImageDraw

from studio.artwork import Artwork
from studio.models import ArtworkRequest
from studio.runtime import CodexRuntime


@pytest.mark.asyncio
async def test_native_transparency_preserves_black_ink_and_hair(config, db, monkeypatch):
    art = Artwork(config, db, CodexRuntime(config, db))
    monkeypatch.setattr(art, "status", lambda: {"installed": True})

    async def unexpected_cutout(*args, **kwargs):
        pytest.fail("Already-transparent art must not be re-keyed against its hidden corner RGB")

    monkeypatch.setattr("studio.artwork.run_process", unexpected_cutout)
    image = Image.new("RGBA", (120, 180), (1, 0, 1, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((25, 15, 95, 85), fill=(8, 7, 6, 255))
    draw.rectangle((35, 75, 85, 160), fill=(7, 6, 5, 255))
    raw = io.BytesIO()
    image.save(raw, "PNG")
    request = ArtworkRequest(
        request_key="native-alpha-test",
        asset_id="native-alpha",
        name="Original test ink",
        kind="prop",
        prompt="Isolated original black ink fixture",
    )
    art.enqueue(request, imported=raw.getvalue())
    result = await art.execute(art.claim("test"), "test")
    with Image.open(config.data_dir / result.image.path) as output:
        rgba = output.convert("RGBA")
        black = sum(a > 240 and max(r, g, b) < 20 for r, g, b, a in rgba.getdata())
        assert black > 5_000
        assert rgba.getpixel((0, 0))[3] == 0
    assert not result.approved
