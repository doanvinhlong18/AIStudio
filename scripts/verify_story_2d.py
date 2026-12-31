"""Render isolated original technical drawings; no model calls or production approvals."""

import argparse
import array
import asyncio
import hashlib
import io
import json
import random
import wave
from pathlib import Path

from PIL import Image, ImageDraw

from studio.assets import seed_legacy
from studio.db import Database
from studio.media import Media, probe, validate_media
from studio.models import (
    Actor, AssetPart, AudioSegment, CharacterDefinition, Cue, PartRef, RasterImage,
    ScenePlan, SpriteBinding, Timeline,
)
from studio.process import run_process
from studio.settings import ROOT, Settings
from studio.speech_motion import speech_windows


async def verify(data_dir):
    cfg = Settings(_env_file=None, data_dir=data_dir, r2_auto_upload=False)
    cfg.prepare()
    db = Database(cfg.data_dir / "fixture.sqlite3", r2_auto_upload=False)
    seed_legacy(db)
    parts = []
    for id in ("background", "closed", "open"):
        image = Image.new("RGB" if id == "background" else "RGBA", (1920, 1080) if id == "background" else (1000, 1000), "#d5c7ab" if id == "background" else (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        if id == "background":
            draw.rectangle((0, 850, 1920, 1080), fill="#9cab81")
        else:
            draw.rounded_rectangle((355, 470, 645, 950), 30, fill="#688f9f", outline="#202020", width=8)
            draw.ellipse((320, 160, 680, 500), fill="#eed0a1", outline="#202020", width=8)
            draw.ellipse((410, 290, 435, 320), fill="#202020")
            draw.ellipse((565, 290, 590, 320), fill="#202020")
            if id == "open":
                draw.ellipse((450, 360, 550, 430), fill="#202020")
            else:
                draw.line((450, 395, 550, 395), fill="#202020", width=7)
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        sha = hashlib.sha256(buffer.getvalue()).hexdigest()
        target = cfg.data_dir / f"library/images/{sha}.png"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(buffer.getvalue())
        parts.append(AssetPart(id=id, name="Technical fixture " + id, kind="background" if id == "background" else "sprite",
                              image=RasterImage(path=f"library/images/{sha}.png", sha256=sha, width=image.width, height=image.height),
                              sprite=None if id == "background" else SpriteBinding(character=PartRef(id="an"), mouth=id),
                              mouth_patch={"x": 0.44, "y": 0.35, "width": 0.12, "height": 0.09} if id == "open" else None,
                              anchor=(500, 950), approved=False, source="Original geometric technical fixture; not production art"))
    rng = random.Random(7)
    values = array.array("h", (rng.randint(-1200, 1200) if 0.6 <= i / 48000 < 2.4 else 0 for i in range(4 * 48000)))
    audio_path = cfg.data_dir / "artifacts/activity.wav"
    with wave.open(str(audio_path), "wb") as writer:
        writer.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        writer.writeframes(values.tobytes())
    audio = [AudioSegment(text="Technical waveform fixture", path="artifacts/activity.wav", duration=4, cache_key="fixture", speaker_id="an")]
    scene = ScenePlan(id="fixture", background=PartRef(id="background"),
                      actors=[Actor(character=PartRef(id="an"), sprite=PartRef(id="closed"), rest_sprite=PartRef(id="closed"), talking_sprite=PartRef(id="open"))],
                      duration_frames=120, audio=audio, cues=[Cue(text="TECHNICAL FIXTURE", start=0, end=4)], speech_windows=speech_windows(audio, cfg.data_dir))
    timeline = Timeline(series_name="TECHNICAL FIXTURE", width=1920, height=1080, animation_mode="limited_2d",
                        scenes=[scene], parts=parts, characters=[CharacterDefinition.model_validate(db.get("characters", "an"))])
    artifacts = await Media(cfg, db).render(timeline, "fixture", 1, refresh_scene_ids=["fixture"])
    output = cfg.data_dir / artifacts["video"]
    report = await probe(output)
    issues = validate_media(report, 4, width=1920, height=1080, duration_range=(4, 4))
    counts = {}
    for name, frame in (("silent", 9), ("open", 24), ("closed", 90)):
        target = cfg.data_dir / f"{name}.png"
        await run_process(["ffmpeg", "-y", "-v", "error", "-i", output, "-vf", f"select=eq(n\\,{frame})", "-frames:v", "1", target])
        with Image.open(target) as image:
            crop = image.convert("RGB").crop((925, 460, 995, 520))
            counts[name] = sum(max(pixel) < 90 for pixel in crop.getdata())
    if counts["open"] < counts["closed"] + 500 or counts["open"] < counts["silent"] + 500:
        issues.append("Mouth alternatives did not visibly change during speech and close in silence")
    result = {"passed": not issues, "video": str(output), "dimensions": [1920, 1080], "frames": 120,
              "mouth_dark_pixels": counts, "issues": issues,
              "limits": "Original geometric fixture and nonmusical noise activity; no AI generation, production art or approvals."}
    (cfg.data_dir / "verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=ROOT / ".runtime/story-2d-check")
    asyncio.run(verify(parser.parse_args().data_dir))
