"""Queue five unnamed designs through the studio worker; export originals and reusable PNGs."""

import argparse
import json
import shutil
import sys

from PIL import Image, ImageDraw, ImageFont

from studio.artwork import Artwork
from studio.assets import digest
from studio.cast import install_neutral_cast
from studio.db import Database
from studio.media import atomic_json
from studio.models import ArtworkRequest, PartRef
from studio.runtime import CodexRuntime
from studio.settings import ROOT, settings

PACK = ROOT / "output/imagegen/cast-neutral-v1"


def make_sheet(entries, directory=PACK):
    sheet = Image.new("RGB", (1200, 1240), "#f7f1e7")
    draw = ImageDraw.Draw(sheet)
    try:
        title = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 34)
        font = ImageFont.truetype("C:/Windows/Fonts/arial.ttf", 24)
    except OSError:
        title = ImageFont.load_default(size=34)
        font = ImageFont.load_default(size=24)
    draw.text((600, 38), "5 mẫu nhân vật — chưa đặt danh tính", font=title, fill="#4b3832", anchor="mt")
    draw.text(
        (600, 85), "3 nam · 2 nữ · cùng phong cách sticker viền kem", font=font, fill="#876d5a", anchor="mt"
    )
    for entry, (x, y) in zip(
        entries, [(0, 145), (400, 145), (800, 145), (200, 685), (600, 685)], strict=True
    ):
        image = Image.open(directory / entry["file"]).convert("RGBA")
        image = image.crop(image.getchannel("A").getbbox())
        image.thumbnail((350, 450), Image.Resampling.LANCZOS)
        sheet.paste(image, (x + (400 - image.width) // 2, y), image)
        draw.text((x + 200, y + 470), entry["name"], font=font, fill="#4b3832", anchor="mt")
    sheet.save(directory / "contact-sheet.png")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--queue",
        action="store_true",
        help="Use quota for five distinct character images via the normal worker",
    )
    parser.add_argument(
        "--export", action="store_true", help="Copy completed originals, PNGs, prompts and pack manifest"
    )
    parser.add_argument(
        "--install", action="store_true", help="Install the saved pack into an existing workspace without AI"
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = settings()
    db = Database(cfg.data_dir / "studio.sqlite3")
    artwork = Artwork(cfg, db, CodexRuntime(cfg, db))
    if args.install:
        print(json.dumps(install_neutral_cast(db), ensure_ascii=False))
        return
    brief = json.loads((PACK / "briefs.json").read_text(encoding="utf-8"))
    reference = db.get("characters", "binh")["base_sprite"]
    jobs = []
    for design in brief["characters"]:
        key = f"neutral-cast-v1-{design['id']}"
        try:
            job = artwork.get(digest({"request_key": key})[:24])
        except KeyError:
            if not args.queue:
                raise ValueError("Use --queue once to create the five requests; this uses image quota")
            job = artwork.enqueue(
                ArtworkRequest(
                    request_key=key,
                    asset_id=design["id"] + "-neutral",
                    name=design["label"] + " — đứng nghỉ",
                    kind="sprite",
                    new_character={"id": design["id"], "name": design["label"]},
                    reference=PartRef.model_validate(reference),
                    prompt=design["brief"],
                    tags=["sticker", "cream-outline", "unnamed", design["gender"], "neutral-cast-v1"],
                )
            )
        jobs.append((design, job))
    print(
        json.dumps(
            [
                {"name": d["label"], "id": j.id, "state": j.state, "step": j.step, "error": j.error}
                for d, j in jobs
            ],
            ensure_ascii=False,
        )
    )
    if not args.export:
        return
    if any(job.state != "completed" for _, job in jobs):
        raise ValueError(
            "Wait until all five jobs complete; failed image requests are never replayed automatically"
        )
    entries = []
    for design, job in jobs:
        part = db.get("parts", job.result.id, job.result.version)
        char = db.get("characters", design["id"], part["sprite"]["character"]["version"])
        stem = design["id"]
        shutil.copyfile(cfg.data_dir / part["image"]["path"], PACK / f"{stem}.png")
        shutil.copyfile(artwork.folder(job.id) / "original.png", PACK / f"{stem}-original.png")
        provenance = json.loads((artwork.folder(job.id) / "provenance.json").read_text(encoding="utf-8"))
        atomic_json(
            PACK / f"{stem}.metadata.json",
            {**provenance, "character": char, "gender_design": design["gender"], "identity": None},
        )
        entries.append(
            {
                "id": char["id"],
                "name": char["name"],
                "gender_design": design["gender"],
                "asset_id": part["id"],
                "file": f"{stem}.png",
                "sha256": part["image"]["sha256"],
                "width": part["image"]["width"],
                "height": part["image"]["height"],
                "tags": part["tags"],
            }
        )
    make_sheet(entries)
    atomic_json(PACK / "manifest.json", {"id": "neutral-cast-v1", "approved": False, "characters": entries})
    print(json.dumps(install_neutral_cast(db), ensure_ascii=False))
    print("Saved five designs, originals, metadata and contact-sheet.png; all await human review.")


if __name__ == "__main__":
    main()
