"""Verify the 9Router image-edit route with an existing versioned character still."""

import argparse
import asyncio
import shutil
import sys

from studio.artwork import Artwork
from studio.assets import digest
from studio.db import Database
from studio.media import atomic_json
from studio.models import ArtworkRequest
from studio.runtime import CodexRuntime
from studio.settings import ROOT, Settings


async def main(live=False, publish=False, retry=False):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = Settings()
    live_data = cfg.data_dir
    cfg.data_dir = ROOT / ".runtime/artwork-validation"
    cfg.prepare()
    db = Database(cfg.data_dir / "studio.sqlite3")
    base = db.get("parts", "binh-sticker-idle", 1)
    art = Artwork(cfg, db, CodexRuntime(cfg, db))
    req = ArtworkRequest(
        request_key="smoke-binh-wave-reference-v1",
        asset_id="binh-sticker-wave",
        name="Bình — vui, vẫy tay",
        kind="sprite",
        reference={"id": base["id"], "version": 1},
        sprite={"character": {"id": "binh", "version": 1}, "expression": "happy", "motion": "wave"},
        tags=["sticker", "binh", "wave"],
        prompt="Use exactly the same woman as in the reference: same compact high bun behind the head, face, dusty rose blouse, cream collar, cocoa trousers and cream sneakers. Draw her happily smiling and waving with her right hand beside her shoulder. Keep the other arm relaxed. Keep identical full-body proportions, cream sticker outline, illustration style and warm palette. Full silhouette visible with generous margin. One figure, no grid. Perfectly flat magenta background. No ground shadow.",
    )
    try:
        job = art.get(digest({"request_key": req.request_key})[:24])
    except KeyError:
        if not live:
            raise ValueError("Pass --live to verify image edits; it uses one image request's quota")
        job = art.enqueue(req)
    if job.state == "failed" and retry:
        job = art.retry(job.id)
    if job.state != "completed":
        if job.state != "queued":
            raise ValueError(f"Job requires manual retry: {job.error}")
        claimed = art.claim("reference-smoke")
        if not claimed or claimed.id != job.id:
            raise ValueError("Another artwork job is ahead of this probe")
        task = asyncio.create_task(art.execute(claimed, "reference-smoke"))
        try:
            while not task.done():
                await asyncio.wait([task], timeout=2)
                art.heartbeat(claimed.id, "reference-smoke")
            await task
        except Exception as exc:
            art.fail(claimed.id, "reference-smoke", str(exc))
            raise
    part = db.get("parts", art.get(job.id).result.id, art.get(job.id).result.version)
    out = ROOT / "output/imagegen"
    shutil.copyfile(art.folder(job.id) / "original.png", out / "binh-sticker-wave-v1-original.png")
    shutil.copyfile(cfg.data_dir / part["image"]["path"], out / "binh-sticker-wave-v1.png")
    atomic_json(
        out / "binh-sticker-wave-v1.metadata.json",
        {"approved": False, "status": "art-review", "request": req.model_dump(mode="json"), "asset": part},
    )
    print("Reference image edit and sprite-gen cutout passed; candidate still requires art review.")
    if publish:
        cfg.data_dir = live_data
        cfg.prepare()
        production = Database(cfg.data_dir / "studio.sqlite3")
        char = production.get("characters", "binh")
        target = Artwork(cfg, production, CodexRuntime(cfg, production))
        if any(
            p["id"] == part["id"] and p.get("image", {}).get("sha256") == part["image"]["sha256"]
            for p in production.active_library("parts")
        ):
            print("The active library already contains this pose; preserving its approval.")
            return
        imported = req.model_copy(
            update={
                "request_key": f"published-binh-sticker-wave-character-{char['version']}",
                "reference": None,
                "sprite": req.sprite.model_copy(
                    update={"character": req.sprite.character.model_copy(update={"version": char["version"]})}
                ),
            }
        )
        target.enqueue(imported, imported=(out / "binh-sticker-wave-v1-original.png").read_bytes())
        print("Queued the unapproved wave candidate in the active library.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--retry", action="store_true", help="Explicitly retry a failed probe; may use quota")
    args = parser.parse_args()
    asyncio.run(main(args.live, args.publish, args.retry))
