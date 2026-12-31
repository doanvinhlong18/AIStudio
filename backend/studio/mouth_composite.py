"""Keep the reviewed body pixel-identical; copy only an inspected mouth patch."""

import io
import hashlib

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .assets import digest, store_part, validate_image
from .models import AssetPart, MouthPatchPlan, PartRef, RasterImage
from .media import atomic_json


def pixels(rect, size):
    w, h = size
    x, y = round(rect.x * w), round(rect.y * h)
    return (
        x,
        y,
        min(w, max(x + 1, round((rect.x + rect.width) * w))),
        min(h, max(y + 1, round((rect.y + rect.height) * h))),
    )


def composite_mouth(rest, opened, plan):
    """All pixels outside target remain exactly the rest frame, including alpha."""
    plan = MouthPatchPlan.model_validate(plan)
    if not plan.usable or plan.issues:
        raise ValueError("Chưa xác minh được vùng miệng để ghép ổn định")
    base = rest.convert("RGBA")
    source = opened.convert("RGBA")
    box = pixels(plan.target, base.size)
    crop = source.crop(pixels(plan.source, source.size)).resize(
        (box[2] - box[0], box[3] - box[1]), Image.Resampling.LANCZOS
    )
    target = base.crop(box)
    original, patch = np.array(target), np.array(crop)
    if (
        min(target.size) < 4
        or np.mean(patch[:, :, 3] > 200) < 0.75
        or np.mean(original[:, :, 3] > 200) < 0.75
    ):
        raise ValueError("Vùng miệng nằm ngoài khuôn mặt hoặc quá nhỏ; cần kiểm tra lại")
    # Match surrounding skin/beard, preventing a differently colored rectangle.
    h, w = patch.shape[:2]
    yy, xx = np.ogrid[:h, :w]
    ring = ((xx - w / 2) / (w / 2)) ** 2 + ((yy - h / 2) / (h / 2)) ** 2 > 0.65
    ring &= (patch[:, :, 3] > 240) & (original[:, :, 3] > 240)
    if ring.sum() > 8:
        correction = np.median(original[ring, :3].astype(float) - patch[ring, :3].astype(float), axis=0)
        patch[:, :, :3] = np.clip(
            patch[:, :, :3].astype(float) + np.clip(correction, -25, 25), 0, 255
        ).astype("uint8")
    mask = Image.new("L", target.size)
    inset = max(1, round(min(target.size) * 0.06))
    ImageDraw.Draw(mask).ellipse((inset, inset, w - 1 - inset, h - 1 - inset), fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(max(0.6, min(2, min(target.size) * 0.04))))
    # Keep original silhouette and alpha even for a mouth next to the beard edge.
    patch[:, :, 3] = original[:, :, 3]
    merged = Image.composite(Image.fromarray(patch), target, mask)
    base.paste(merged, box[:2])
    return base


async def stabilize_mouth(cfg, db, runtime, ep, rest_ref, open_ref, check):
    rest = AssetPart.model_validate(db.require_active("parts", rest_ref.id, rest_ref.version))
    opened = AssetPart.model_validate(db.require_active("parts", open_ref.id, open_ref.version))
    if not rest.image or not opened.image or not rest.sprite or not opened.sprite:
        raise ValueError("Cặp miệng cần ảnh PNG đã gắn đúng nhân vật")
    a, b = rest.sprite, opened.sprite
    if (a.character, a.expression, a.motion, a.view, a.facing) != (
        b.character,
        b.expression,
        b.motion,
        b.view,
        b.facing,
    ):
        raise ValueError("Cặp miệng không cùng tư thế, nhân vật và góc nhìn")
    marker = "mouth-base-" + rest.image.sha256[:24]
    if "mouth-stabilized-v2" in opened.tags and marker in opened.tags and opened.mouth_patch:
        return open_ref
    if not db.capability("vision"):
        raise ValueError("Cần khả năng đọc ảnh để xác định đúng vùng miệng; không tự thay cả thân người")
    validate_image(db, rest)
    validate_image(db, opened)
    key = "mouth-patch:" + digest({"rest": rest.image.sha256, "open": opened.image.sha256, "version": 1})
    proof = db.capability(key)
    if not proof:
        result = await runtime.run(
            "quality",
            {
                "instruction": "Image 1 is the fixed closed-mouth body. Image 2 is the generated open-mouth alternate. Locate only the mouth, with a small skin/beard margin. Rectangles use normalized coordinates of the full PNG, including transparent margins. Make target and source cover matching visible mouth areas, with enough target height for the open mouth. Exclude eyes, nose, outer jaw, hair and body. This is mouth localization only, not an approval.",
                "rest": rest_ref.model_dump(),
                "open": open_ref.model_dump(),
                "rest_size": [rest.image.width, rest.image.height],
                "open_size": [opened.image.width, opened.image.height],
            },
            MouthPatchPlan,
            ep.id,
            images=[cfg.data_dir / rest.image.path, cfg.data_dir / opened.image.path],
            skill_name="mouth-patch",
        )
        check()
        proof = MouthPatchPlan.model_validate(result.model_dump()).model_dump(mode="json")
        db.capability(key, proof)
    plan = MouthPatchPlan.model_validate(proof)
    identity = digest({"rest": rest.image.sha256, "open": opened.image.sha256, "plan": proof, "version": 2})[
        :32
    ]
    id = "mouth-stable-" + identity
    try:
        existing = AssetPart.model_validate(db.require_active("parts", id, 1))
        validate_image(db, existing)
        return PartRef(id=id)
    except KeyError:
        pass
    with (
        Image.open(cfg.data_dir / rest.image.path) as original,
        Image.open(cfg.data_dir / opened.image.path) as alternate,
    ):
        image = composite_mouth(original, alternate, plan)
    raw = io.BytesIO()
    image.save(raw, "PNG")
    content = raw.getvalue()
    sha = hashlib.sha256(content).hexdigest()
    path = cfg.data_dir / "library/images" / f"{sha}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        partial = path.with_suffix(".mouth-partial.png")
        partial.write_bytes(content)
        partial.replace(path)
    part = opened.model_copy(
        deep=True,
        update={
            "id": id,
            "version": 1,
            "approved": False,
            "anchor": rest.anchor,
            "mouth_patch": plan.target,
            "image": RasterImage(
                path=path.relative_to(cfg.data_dir).as_posix(),
                sha256=sha,
                width=image.width,
                height=image.height,
            ),
            "tags": list(dict.fromkeys([*opened.tags, "mouth-stabilized-v2", marker])),
            "source": f"Local mouth-only composite; rest {rest.id}@{rest.version}; alternate {opened.id}@{opened.version}; original body pixels preserved.",
        },
    )
    check()
    validate_image(db, part)
    store_part(db, part)
    atomic_json(
        cfg.data_dir / "jobs" / f"{id}.json",
        {
            "rest": rest_ref.model_dump(),
            "open": open_ref.model_dump(),
            "plan": proof,
            "result": {"id": id, "version": 1},
            "human_approved": False,
        },
    )
    db.event("performance.mouth_stabilized", {"character": rest.sprite.character.id, "part": id}, ep.id)
    return PartRef(id=id)
