"""Real sprite-gen + renderer smoke check. --live explicitly permits one 9Router image call."""

import argparse
import asyncio
import json
import shutil
import sys
import wave

from studio.artwork import Artwork
from studio.assets import digest, seed
from studio.db import Database
from studio.media import Media, atomic_json, probe
from studio.models import Actor, ArtworkRequest, AudioSegment, PartRef, ScenePlan, Timeline
from studio.runtime import CodexRuntime
from studio.settings import ROOT, Settings


async def main(live=False, publish=False):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    cfg = Settings()
    live_data_dir = cfg.data_dir
    cfg.data_dir = ROOT / ".runtime/artwork-validation"
    cfg.prepare()
    db = Database(cfg.data_dir / "studio.sqlite3")
    seed(db)
    art = Artwork(cfg, db, CodexRuntime(cfg, db))
    if not art.status()["installed"]:
        raise ValueError("Run scripts/setup_spritegen.py first")
    background = art.enqueue(
        ArtworkRequest(
            request_key="smoke-room-background-v1",
            asset_id="painted-room",
            name="Phòng Việt Nam — nền vẽ",
            kind="background",
            prompt="Nền phòng Việt Nam đã tạo qua 9Router; nhập bản crop 9:16.",
        ),
        imported=(ROOT / "output/imagegen/vietnamese-room-v2-portrait.png").read_bytes(),
    )
    if background.state != "completed":
        await art.execute(art.claim("smoke"), "smoke")
    background = db.get("parts", art.get(background.id).result.id, art.get(background.id).result.version)
    request = ArtworkRequest(
        request_key="smoke-binh-sticker-v1",
        asset_id="binh-sticker-idle",
        name="Bình — sticker đứng nghỉ",
        kind="sprite",
        sprite={"character": {"id": "binh", "version": 1}},
        tags=["sticker", "cream-outline", "binh"],
        prompt="A polished original Vietnamese young adult woman named Binh, friendly calm smile, dark brown eyes, warm light skin, dark hair swept into a SMALL compact high bun BEHIND the top of her head. Both cheeks and face completely unobstructed. Muted dusty rose short-sleeve blouse with a cream collar, dark cocoa ankle-length trousers, simple cream sneakers. Chibi proportions around 3 heads tall. Front three-quarter stance, arms resting naturally at sides. Elegant cohesive hand-painted editorial cartoon illustration, confident fine dark linework, thick cream sticker outline, subtle warm shading, refined readable hands and facial features. Warm ochre and muted sage palette accents that fit a sunlit Vietnamese interior. One character, full body from bun to shoes, generous margin. Not pixel art. No accessories floating beside the face.",
    )
    output = ROOT / "output/imagegen"
    original = output / "binh-sticker-v1-original.png"
    if not live and not original.is_file():
        raise ValueError("Pass --live to generate the first still, or provide the saved original PNG")
    try:
        job = art.get(digest({"request_key": request.request_key})[:24])
    except KeyError:
        job = art.enqueue(request, imported=None if live else original.read_bytes())
    if job.state != "completed":
        claimed = art.claim("smoke")
        if not claimed:
            raise ValueError(f"Artwork requires manual retry: {art.get(job.id).error}")
        task = asyncio.create_task(art.execute(claimed, "smoke"))
        while not task.done():
            await asyncio.wait([task], timeout=2)
            art.heartbeat(claimed.id, "smoke")
        await task
    sprite = db.get("parts", art.get(job.id).result.id, art.get(job.id).result.version)
    output.mkdir(exist_ok=True)
    shutil.copyfile(art.folder(job.id) / "original.png", original)
    shutil.copyfile(cfg.data_dir / sprite["image"]["path"], output / "binh-sticker-v1.png")
    atomic_json(
        output / "binh-sticker-v1.metadata.json",
        {
            "approved": False,
            "status": "art-review",
            "asset": sprite,
            "request": request.model_dump(mode="json"),
        },
    )
    silence = cfg.data_dir / "artifacts/silence.wav"
    with wave.open(str(silence), "wb") as writer:
        writer.setnchannels(1)
        writer.setsampwidth(2)
        writer.setframerate(48000)
        writer.writeframes(b"\0\0" * 480000)
    timeline = Timeline(
        scenes=[
            ScenePlan(
                id="s0",
                background=PartRef(id=background["id"], version=background["version"]),
                actors=[
                    Actor(
                        character=PartRef(id="binh"),
                        sprite=PartRef(id=sprite["id"], version=sprite["version"]),
                        x=0.5,
                    )
                ],
                camera="push",
                duration_frames=300,
                cues=[],
                audio=[
                    AudioSegment(
                        text="", path="artifacts/silence.wav", duration=10, cache_key="silent-fixture"
                    )
                ],
            )
        ],
        parts=[background, sprite],
        characters=[db.get("characters", "binh", 1)],
    )
    files = await Media(cfg, db).render(timeline, "spritegen-smoke", 1)
    info = await probe(cfg.data_dir / files["video"])
    video = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (video["width"], video["height"], video["codec_name"], video["r_frame_rate"]) == (
        1080,
        1920,
        "h264",
        "30/1",
    )
    assert abs(float(video["duration"]) - 10) < 1 / 30
    # AAC padding and loudnorm may extend container duration beyond the video stream.
    assert 9.9 <= float(info["format"]["duration"]) <= 10.25
    assert any(s["codec_type"] == "audio" and s["codec_name"] == "aac" for s in info["streams"])
    atomic_json(
        cfg.data_dir / "verification.json",
        {
            "passed": True,
            "approved": False,
            "files": files,
            "width": 1080,
            "height": 1920,
            "fps": 30,
            "duration": info["format"]["duration"],
        },
    )
    print(
        json.dumps(
            {
                "passed": True,
                "video": str(cfg.data_dir / files["video"]),
                "thumbnail": str(cfg.data_dir / files["thumbnail"]),
                "sprite": str(output / "binh-sticker-v1.png"),
            },
            ensure_ascii=False,
        )
    )
    if publish:
        cfg.data_dir = live_data_dir
        cfg.prepare()
        production = Database(cfg.data_dir / "studio.sqlite3")
        seed(production)
        target = Artwork(cfg, production, CodexRuntime(cfg, production))
        preview_dir = cfg.data_dir / "artifacts/spritegen-preview/1"
        preview_dir.mkdir(parents=True, exist_ok=True)
        preview_files = {}
        for kind, relative in files.items():
            source = ROOT / ".runtime/artwork-validation" / relative
            destination = preview_dir / source.name
            partial = destination.with_suffix(destination.suffix + ".partial")
            shutil.copyfile(source, partial)
            partial.replace(destination)
            preview_files[kind] = destination.relative_to(cfg.data_dir).as_posix()
        atomic_json(
            preview_dir / "metadata.json",
            {
                "fixture": True,
                "human_approved": False,
                "duration": float(info["format"]["duration"]),
                "issues": [],
                "sample_kind": "sprite-art",
                "artifacts": preview_files,
            },
        )
        char = production.get("characters", "binh")
        for part, raw in [
            (background, (ROOT / "output/imagegen/vietnamese-room-v2-portrait.png").read_bytes()),
            (sprite, original.read_bytes()),
        ]:
            if any(
                p["id"] == part["id"] and p.get("image", {}).get("sha256") == part["image"]["sha256"]
                for p in production.active_library("parts")
            ):
                continue
            binding = (
                {"character": {"id": "binh", "version": char["version"]}}
                if part["kind"] == "sprite"
                else None
            )
            req = ArtworkRequest(
                request_key=f"published-{part['id']}-character-{char['version']}",
                asset_id=part["id"],
                name=part["name"],
                kind=part["kind"],
                prompt="Nhập ảnh mẫu đã kiểm thử; chờ người dùng duyệt mỹ thuật.",
                sprite=binding,
                tags=part["tags"],
            )
            published = target.enqueue(req, imported=raw)
            if published.state == "queued":
                # Normal studio worker will process it; never claim another user's job here.
                print(f"Queued draft in studio: {published.request.name}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="Use 9Router quota to create one reference still")
    parser.add_argument(
        "--publish", action="store_true", help="Queue the two unapproved samples in the active library"
    )
    args = parser.parse_args()
    asyncio.run(main(args.live, args.publish))
