import io
import hashlib
from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from studio.models import AssetPart, MouthPatchPlan, PartRef, RasterImage, SpriteBinding
from studio.mouth_composite import composite_mouth, pixels, stabilize_mouth


def pictures():
    rest = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rest)
    draw.rectangle((25, 25, 175, 195), fill="#dc9b68")
    draw.line((95, 84, 106, 84), fill="#252120", width=2)
    opened = Image.new("RGBA", (200, 200))
    draw = ImageDraw.Draw(opened)
    draw.rectangle((20, 20, 180, 198), fill=(10, 10, 10, 255))  # Deliberately different body.
    draw.rectangle((80, 70, 120, 110), fill="#d99c6a")
    draw.ellipse((95, 80, 106, 94), fill="#352020")
    return rest, opened


def plan():
    return MouthPatchPlan(
        usable=True,
        target=dict(x=0.45, y=0.375, width=0.1, height=0.15),
        source=dict(x=0.45, y=0.375, width=0.1, height=0.15),
        issues=[],
    )


def test_only_mouth_pixels_change_even_if_generated_body_is_different():
    rest, opened = pictures()
    result = composite_mouth(rest, opened, plan())
    before, after = np.array(rest), np.array(result)
    box = pixels(plan().target, rest.size)
    mask = np.ones((200, 200), dtype=bool)
    mask[box[1] : box[3], box[0] : box[2]] = False
    assert np.array_equal(before[mask], after[mask])
    assert np.array_equal(before[:, :, 3], after[:, :, 3])
    assert np.any(before[~mask] != after[~mask])


def test_rejects_uninspected_or_transparent_patch():
    rest, opened = pictures()
    with pytest.raises(ValueError):
        composite_mouth(rest, opened, plan().model_copy(update={"usable": False}))
    blank = Image.new("RGBA", (200, 200))
    with pytest.raises(ValueError):
        composite_mouth(rest, blank, plan())
    with pytest.raises(ValueError):
        MouthPatchPlan(
            usable=True, target=dict(x=0.99, y=0.1, width=0.1, height=0.1), source=plan().source, issues=[]
        )


def test_short_dialogue_preview_adds_only_two_frames_and_preserves_every_word():
    from scripts.story_pilot import preview_timing
    from studio.models import AudioSegment

    audio = [
        AudioSegment(
            text="Câu thoại đầy đủ, giữ nguyên tốc độ nói.",
            path="artifacts/test.wav",
            duration=4.88,
            cache_key="test",
        )
    ]
    cues, frames = preview_timing(audio)
    assert frames == 149 and frames / 30 < 5
    assert " ".join(c.text.replace("\n", " ") for c in cues) == audio[0].text
    assert frames >= 4.88 * 30


@pytest.mark.asyncio
async def test_composite_is_versioned_unapproved_and_reused_without_more_ai(config, db):
    def save(id, image, mouth):
        raw = io.BytesIO()
        image.save(raw, "PNG")
        content = raw.getvalue()
        sha = hashlib.sha256(content).hexdigest()
        path = config.data_dir / f"library/images/{sha}.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        part = AssetPart(
            id=id,
            name=id,
            kind="sprite",
            approved=True,
            image=RasterImage(path=f"library/images/{sha}.png", sha256=sha, width=200, height=200),
            sprite=SpriteBinding(character=PartRef(id="an"), mouth=mouth),
        )
        db.put("parts", part)
        return PartRef(id=id)

    rest, opened = pictures()
    base = save("rest", rest, "closed")
    alternate = save("open", opened, "open")
    db.capability("vision", True)

    class Runtime:
        calls = 0

        async def run(self, *args, **kwargs):
            self.calls += 1
            return plan()

    runtime = Runtime()
    ep = SimpleNamespace(id="test")
    first = await stabilize_mouth(config, db, runtime, ep, base, alternate, lambda: None)
    second = await stabilize_mouth(config, db, runtime, ep, base, alternate, lambda: None)
    assert first == second and runtime.calls == 1
    part = AssetPart.model_validate(db.get("parts", first.id))
    assert not part.approved and "mouth-stabilized-v2" in part.tags
    assert part.mouth_patch == plan().target
    assert db.get("parts", "open")["approved"]  # Existing reviewed alternate is not overwritten.
    assert await stabilize_mouth(config, db, runtime, ep, base, first, lambda: None) == first
    assert runtime.calls == 1
