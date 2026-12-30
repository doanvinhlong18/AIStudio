"""Verify real clip rendering, the review gate and ordered assembly in isolated technical data."""

import argparse
import asyncio
import hashlib
import json
import uuid
from pathlib import Path

from PIL import Image

from studio.db import Database
from studio.media import Media, probe, validate_media
from studio.models import Timeline
from studio.process import run_process
from studio.settings import ROOT, Settings
from verify_story_2d import verify as verify_drawings


async def verify(data_dir):
    # Original geometric drawings + nonmusical noise, never production assets or generated art.
    await verify_drawings(data_dir)
    cfg = Settings(_env_file=None, data_dir=data_dir, r2_auto_upload=False)
    cfg.prepare()
    db = Database(cfg.data_dir / "fixture.sqlite3", r2_auto_upload=False)
    timeline = Timeline.model_validate_json((cfg.data_dir / "jobs/fixture-1-timeline.json").read_text(encoding="utf-8"))
    second = timeline.scenes[0].model_copy(deep=True)
    second.id = "second"
    second.actors[0].x = 0.7
    second.cues[0].text = "SECOND TECHNICAL SCENE"
    timeline.scenes.append(second)
    media = Media(cfg, db)
    episode_id = "scene-review-" + uuid.uuid4().hex[:8]
    previews = await media.render_scenes(timeline, episode_id, 1)
    assert len(previews) == 2 and all(not p.approved for p in previews)
    assert not (cfg.data_dir / "artifacts" / episode_id / "1/film.mp4").exists()
    try:
        await media.assemble(timeline, episode_id, 1, previews)
    except ValueError:
        blocked_before_review = True
    else:
        raise AssertionError("Assembly bypassed the scene review gate")
    # Simulate explicit approval strictly inside this isolated technical fixture.
    for preview in previews:
        preview.approved = True
    artifacts = await media.assemble(timeline, episode_id, 1, previews)
    output = cfg.data_dir / artifacts["video"]
    issues = validate_media(await probe(output), 8, width=1920, height=1080, duration_range=(8, 8))
    centers = []
    for name, frame in (("first", 30), ("second", 150)):
        target = cfg.data_dir / f"assembled-{name}.png"
        await run_process(["ffmpeg", "-y", "-v", "error", "-i", output, "-vf", f"select=eq(n\\,{frame})", "-frames:v", "1", target])
        with Image.open(target) as image:
            pixels = image.convert("RGB")
            xs = [x for y in range(550, 850, 4) for x in range(300, 1750, 4)
                  if 80 < pixels.getpixel((x, y))[0] < 130 and 120 < pixels.getpixel((x, y))[1] < 170 and 140 < pixels.getpixel((x, y))[2] < 190]
            centers.append(sum(xs) / max(1, len(xs)))
    if centers[1] - centers[0] < 200:
        issues.append("Actual assembled frames did not preserve scene ordering/staging")
    first_before = hashlib.sha256((cfg.data_dir / previews[0].path).read_bytes()).hexdigest()
    replacement = await media.render_scenes(timeline, episode_id, 2, scene_ids=["second"], refresh_scene_ids=["second"])
    assert len(replacement) == 1 and not replacement[0].approved
    assert replacement[0].path != previews[1].path and (cfg.data_dir / previews[1].path).exists()
    assert hashlib.sha256((cfg.data_dir / previews[0].path).read_bytes()).hexdigest() == first_before
    result = {"passed": not issues, "video": str(output), "clips": [p.path for p in previews],
              "blocked_before_review": blocked_before_review, "actor_centers": centers,
              "targeted_rerender_preserved_first_clip": True, "issues": issues,
              "limits": "Original geometric fixture; isolated approval simulation, no production approvals or AI generation."}
    (cfg.data_dir / "scene-verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / ".runtime/scene-review-check")
    asyncio.run(verify(parser.parse_args().data_dir))
