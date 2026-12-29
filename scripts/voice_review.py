"""Make a local A/B of caption-sized TTS versus a continuous, slightly faster reading."""

import asyncio
import json
import sys

from studio.db import Database
from studio.media import Media, atomic_json, audio_duration, narration_chunks
from studio.process import run_process
from studio.settings import ROOT, Settings

TEXT = (
    "Bình cứ tưởng hôm nay sẽ là một ngày bình thường. "
    "Ai ngờ, vừa mở cửa, cô đã thấy một chiếc hộp ngay trước nhà. "
    "Khoan đã... ai để nó ở đây nhỉ? "
    "Bình cúi xuống, nhìn quanh một lượt, rồi bật cười. "
    "Hóa ra, câu trả lời lại đơn giản hơn cô nghĩ."
)


async def main():
    cfg = Settings()
    cfg.data_dir = ROOT / ".runtime/voice-review-local"
    cfg.prepare()
    output = ROOT / "output/voice-review"
    output.mkdir(parents=True, exist_ok=True)
    media = Media(cfg, Database(cfg.data_dir / "review.sqlite3"))
    old = await media.narrate(TEXT)
    manifest = cfg.data_dir / "caption-audio.txt"
    manifest.write_text(
        "\n".join("file '" + (cfg.data_dir / a.path).as_posix().replace("'", "'\\''") + "'" for a in old),
        encoding="utf-8",
    )
    for source, dest, extra in [
        (manifest, output / "piper-caption-chunks.mp3", ["-f", "concat", "-safe", "0"]),
    ]:
        await run_process(
            [
                "ffmpeg",
                "-y",
                "-v",
                "error",
                *extra,
                "-i",
                source,
                "-af",
                "loudnorm=I=-16:TP=-1.5:LRA=11",
                "-ar",
                "48000",
                "-c:a",
                "libmp3lame",
                "-b:a",
                "128k",
                dest,
            ]
        )
    continuous = cfg.data_dir / "continuous.wav"
    await run_process(
        [
            sys.executable,
            "-m",
            "piper",
            "--model",
            cfg.piper_model,
            "--length-scale",
            "0.94",
            "--sentence-silence",
            "0.12",
            "--output_file",
            continuous,
        ],
        stdin=TEXT,
    )
    await run_process(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            continuous,
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "48000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            output / "piper-continuous.mp3",
        ]
    )
    atomic_json(
        output / "review.json",
        {
            "text": TEXT,
            "engine": "Piper vi_VN-vais1000-medium",
            "human_approved": False,
            "production_changed": False,
            "caption_chunks": narration_chunks(TEXT),
            "baseline": {
                "file": "piper-caption-chunks.mp3",
                "segments": len(old),
                "seconds": sum(a.duration for a in old),
            },
            "continuous": {
                "file": "piper-continuous.mp3",
                "segments": 1,
                "seconds": audio_duration(continuous),
                "length_scale": 0.94,
                "sentence_silence": 0.12,
            },
            "limitation": "Pacing comparison only; same Piper voice. Not a replacement neural voice or a verified match to the supplied reference.",
            "online_probe": {
                "edge_tts": "ConnectionClosedBeforeAudio for NamMinh and HoaiMy",
                "router_speech": "HTTP 502",
                "valid_neural_sample": False,
            },
        },
    )
    print(
        json.dumps(
            {
                "caption_chunks": len(old),
                "caption_seconds": round(sum(a.duration for a in old), 2),
                "continuous_seconds": round(audio_duration(continuous), 2),
                "output": str(output),
            },
            ensure_ascii=True,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
