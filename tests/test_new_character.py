import io

import pytest
from PIL import Image, ImageDraw

from studio.artwork import Artwork
from studio.assets import validate_character
from studio.db import Conflict
from studio.models import ArtworkRequest, CharacterDefinition
from studio.runtime import CodexRuntime


@pytest.mark.asyncio
async def test_new_character_is_published_atomically_as_unapproved_sprite(config, db, monkeypatch):
    artwork = Artwork(config, db, CodexRuntime(config, db))
    monkeypatch.setattr(artwork, "status", lambda: {"installed": True})
    request = ArtworkRequest(
        request_key="new-character-test-001",
        asset_id="male-neutral",
        name="Nam 01 — đứng nghỉ",
        kind="sprite",
        new_character={"id": "male-01", "name": "Nam 01"},
        prompt="One unnamed male character in the current sticker style.",
    )
    image = Image.new("RGB", (100, 180), "#ff00ff")
    ImageDraw.Draw(image).rectangle((30, 20, 70, 160), fill="#8c7755")
    out = io.BytesIO()
    image.save(out, format="PNG")

    async def cutout(args, **kwargs):
        value = Image.new("RGBA", (100, 180))
        ImageDraw.Draw(value).rectangle((30, 20, 70, 160), fill="#8c7755")
        value.save(args[args.index("--out") + 1])

    monkeypatch.setattr("studio.artwork.run_process", cutout)
    queued = artwork.enqueue(request, imported=out.getvalue())
    with pytest.raises(KeyError):
        db.get("characters", "male-01")
    assert "STYLE REFERENCE ONLY" in artwork.prompt(request, "sticker")
    result = await artwork.execute(artwork.claim("test"), "test")
    char = CharacterDefinition.model_validate(db.get("characters", "male-01"))
    assert char.base_sprite.id == result.id and not char.approved and not result.approved
    assert char.render_mode == "sprite" and not any((char.body, char.hair, char.outfit))
    assert result.sprite.character.id == char.id and result.sprite.character.version == char.version
    validate_character(db, char)
    assert artwork.enqueue(request, imported=out.getvalue()).id == queued.id
    assert len([c for c in db.list("characters", True) if c["id"] == "male-01"]) == 1
    with pytest.raises(Conflict):
        artwork.enqueue(
            request.model_copy(update={"request_key": "duplicate-new-character"}), imported=out.getvalue()
        )


def test_new_character_and_existing_binding_are_mutually_exclusive():
    with pytest.raises(ValueError):
        ArtworkRequest(
            request_key="invalid-binding-001",
            asset_id="invalid",
            name="Invalid",
            kind="sprite",
            prompt="A character illustration",
            sprite={"character": {"id": "binh"}},
            new_character={"id": "new", "name": "New"},
        )
