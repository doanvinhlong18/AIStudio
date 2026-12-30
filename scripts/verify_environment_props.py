"""Exercise the installed local cutout and existing Artwork queue with a labelled technical fixture."""

import asyncio
import io
import json

from PIL import Image, ImageDraw

from studio.artwork import Artwork
from studio.assets import seed_legacy
from studio.db import Database
from studio.models import ArtworkRequest
from studio.runtime import CodexRuntime
from studio.settings import ROOT, Settings


async def verify():
    folder = ROOT / ".runtime/environment-prop-validation"
    cfg = Settings(_env_file=None, data_dir=folder)
    cfg.prepare()
    db = Database(folder / "studio.sqlite3")
    seed_legacy(db)
    artwork = Artwork(cfg, db, CodexRuntime(cfg, db))
    if not artwork.status()["installed"]:
        raise ValueError("Install project-local sprite-gen with scripts/setup_spritegen.py first")
    image = Image.new("RGB", (300, 300), "#ff00ff")
    draw = ImageDraw.Draw(image)
    draw.rectangle((60, 80, 240, 115), fill="#8b623e")
    draw.rectangle((75, 115, 95, 250), fill="#6b492e")
    draw.rectangle((205, 115, 225, 250), fill="#6b492e")
    raw = io.BytesIO()
    image.save(raw, format="PNG")
    request = ArtworkRequest(request_key="environment-cutout-fixture-001", asset_id="environment-cutout-fixture",
        name="CONTROLLED RGB PROP FIXTURE", kind="prop", prompt="Controlled geometric cutout fixture; not production concept art.",
        tags=["environment", "technical-fixture"], key_color="magenta")
    first = artwork.enqueue(request, imported=raw.getvalue())
    assert artwork.enqueue(request, imported=raw.getvalue()).id == first.id
    if first.state == "completed":
        from studio.models import AssetPart
        part = AssetPart.model_validate(db.get("parts", first.result.id, first.result.version))
    else:
        if first.state == "failed":
            artwork.retry(first.id)
        job = artwork.claim("local-fixture-verifier")
        if not job:
            raise ValueError("Fixture job is already owned; do not replay local state blindly")
        part = await artwork.execute(job, "local-fixture-verifier")
    output = folder / part.image.path
    with Image.open(output) as cutout:
        alpha = cutout.convert("RGBA").getchannel("A")
        assert cutout.size == (1000,1000) and alpha.getextrema() == (0,255)
    assert not part.approved and artwork.get(first.id).state == "completed"
    report = {"passed": True, "mode": "actual-local-spritegen-cutout-and-artwork-import",
              "fixture": True, "generated_artwork": False, "image_model_calls": 0,
              "approved": False, "spritegen_version": artwork.status()["version"],
              "checks": {"real_cli_cutout": True, "transparent_alpha": True,
                         "normalization_1000x1000": True, "idempotent_import": True,
                         "human_review_preserved": True},
              "output": output.relative_to(ROOT).as_posix()}
    (folder / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(verify()), indent=2))
