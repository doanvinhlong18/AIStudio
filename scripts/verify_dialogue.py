"""Render a short, isolated dialogue fixture; never approve production voices/artwork."""

import asyncio
import hashlib
import json

from studio.assets import seed
from studio.db import Database
from studio.media import Media, atomic_json, probe, scene_timing
from studio.models import (
    Actor,
    AssetPart,
    CharacterDefinition,
    DialogueTurn,
    PartRef,
    ScenePlan,
    ScriptScene,
    Timeline,
    VoiceAssignment,
)
from studio.settings import ROOT, Settings
from studio.voices import Voices


async def main():
    cfg = Settings(_env_file=None, data_dir=ROOT / ".runtime/dialogue-fixture")
    cfg.prepare()
    db = Database(cfg.data_dir / "studio.sqlite3")
    seed(db)
    voices = Voices(db)
    cast = {}
    for id, preset in (("male-01", "Hải Đăng"), ("female-01", "Trúc Ly")):
        try:
            old = db.get("character_voices", id)
        except KeyError:
            old = None
        cast[id] = voices.assign(
            id, VoiceAssignment(preset=preset, expected_version=old["version"] if old else 0)
        )
    script = ScriptScene(
        id="dialogue",
        visual="Hai nhân vật nói chuyện",
        dialogue=[
            DialogueTurn(speaker_id="male-01", text="Khoan đã, cái hộp này của ai thế?"),
            DialogueTurn(speaker_id="female-01", text="Của tớ đấy, cậu đừng mở ra nhé!"),
        ],
    )
    media = Media(cfg, db)
    audio = (await media.dialogue([script], cast))[script.id]
    before = [hashlib.sha256((cfg.data_dir / a.path).read_bytes()).hexdigest() for a in audio]
    again = (await Media(cfg, db).dialogue([script], cast))[script.id]
    assert before == [hashlib.sha256((cfg.data_dir / a.path).read_bytes()).hexdigest() for a in again]
    assert [a.speaker_id for a in again] == ["male-01", "female-01"]
    characters = [CharacterDefinition.model_validate(db.get("characters", id)) for id in cast]
    parts = [AssetPart.model_validate(p) for p in db.active_library("parts", all_versions=True)]
    background = next(p for p in parts if p.kind == "background" and p.image)
    cues, frames = scene_timing(audio)
    timeline = Timeline(
        series_name="Mẫu kiểm thử giọng cố định",
        parts=parts,
        characters=characters,
        voice_cast=cast,
        scenes=[
            ScenePlan(
                id=script.id,
                background=PartRef(id=background.id, version=background.version),
                actors=[
                    Actor(character=PartRef(id=c.id, version=c.version), sprite=c.base_sprite, x=x)
                    for c, x in zip(characters, (0.32, 0.68), strict=True)
                ],
                duration_frames=frames,
                audio=audio,
                cues=cues,
            )
        ],
    )
    artifacts = await media.render(timeline, "fixed-voice-demo", 1)
    report = await probe(cfg.data_dir / artifacts["video"])
    video = next(s for s in report["streams"] if s["codec_type"] == "video")
    sound = next(s for s in report["streams"] if s["codec_type"] == "audio")
    assert (video["width"], video["height"], video["codec_name"], video["r_frame_rate"]) == (
        1080,
        1920,
        "h264",
        "30/1",
    )
    assert sound["codec_name"] == "aac" and sound["sample_rate"] == "48000"
    assert (
        abs(float(report["format"]["duration"]) - frames / 30) < 0.4
    )  # AAC padding/container timestamp tolerance.
    metadata = {
        "fixture": True,
        "human_approved": False,
        "production_changed": False,
        "duration": frames / 30,
        "cache_verified": True,
        "artifacts": artifacts,
        "voice_cast": {id: v.model_dump() for id, v in cast.items()},
    }
    atomic_json(cfg.data_dir / "verification.json", metadata)
    print(
        json.dumps(
            {
                "ok": True,
                "video": str(cfg.data_dir / artifacts["video"]),
                "seconds": frames / 30,
                "cache_verified": True,
            }
        ),
        flush=True,
    )


if __name__ == "__main__":
    asyncio.run(main())
