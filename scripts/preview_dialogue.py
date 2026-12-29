"""Audition local male/female presets without changing production settings."""

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from vieneu_engine import CACHE, load_engine, prepare_models

ROOT = Path(__file__).resolve().parents[1]
PAIRS = {
    "natural": {"male": "Hải Đăng", "female": "Trúc Ly"},
    "playful": {"male": "Adam bựa", "female": "Ngọc Huyền"},
}


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial.json")
    partial.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    partial.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pair", choices=PAIRS, default="natural")
    parser.add_argument(
        "--prepare-models", action="store_true", help="Download/load models; no audition generated"
    )
    parser.add_argument("--check-models", action="store_true", help="Check/load pinned models offline")
    args = parser.parse_args()
    if args.prepare_models:
        prepare_models()
        subprocess.run([sys.executable, str(Path(__file__).resolve()), "--check-models"], check=True)
        return
    import numpy as np
    import soundfile as sf

    if not args.prepare_models and not shutil.which("ffmpeg"):
        parser.error("FFmpeg is required on PATH.")
    output = ROOT / "output/voice-review"
    output.mkdir(parents=True, exist_ok=True)
    print("Loading VieNeu-TTS v3 Turbo, ONNX fp32 on CPU...", flush=True)
    tts, identity = load_engine()
    write_json(CACHE / "model-provenance.json", identity)
    if args.check_models:
        print(json.dumps(identity, ensure_ascii=True), flush=True)
        return

    script = json.loads((output / "dialogue-script.json").read_text(encoding="utf-8"))
    voices = PAIRS[args.pair]
    write_json(output / "vieneu-presets.json", tts.list_preset_voices())
    chunks, timeline, cursor = [], [], 0
    turn_cache = CACHE / "turns"
    turn_cache.mkdir(parents=True, exist_ok=True)
    for index, line in enumerate(script["lines"]):
        voice = voices[line["speaker"]]
        cache_key = hashlib.sha256(
            json.dumps(
                {"text": line["text"], "voice": voice, "engine": identity},
                ensure_ascii=False,
                sort_keys=True,
            ).encode()
        ).hexdigest()
        path = turn_cache / f"{cache_key}.wav"
        started = time.monotonic()
        cache_hit = path.is_file()
        if cache_hit:
            audio, rate = sf.read(path, dtype="float32")
        else:
            print(f"Synthesizing turn {index + 1}/{len(script['lines'])}: {line['speaker']}", flush=True)
            audio = np.asarray(tts.infer(line["text"], voice=voice), dtype=np.float32).reshape(-1)
            rate = tts.sample_rate
        if (
            rate != 48000
            or audio.ndim != 1
            or audio.size < rate * 0.15
            or not np.isfinite(audio).all()
            or np.max(np.abs(audio)) < 0.001
        ):
            raise ValueError(f"Invalid or silent TTS audio in turn {index + 1}")
        if not cache_hit:
            partial = path.with_suffix(".partial.wav")
            sf.write(partial, audio, rate, subtype="PCM_16")
            partial.replace(path)
        timeline.append(
            {
                **line,
                "voice": voice,
                "start": cursor / rate,
                "end": (cursor + len(audio)) / rate,
                "cache_hit": cache_hit,
                "seconds_to_generate": round(time.monotonic() - started, 3),
            }
        )
        pause = np.zeros(round(line["pause_after"] * rate), dtype=np.float32)
        chunks.extend([audio, pause])
        cursor += len(audio) + len(pause)
    final = CACHE / f"dialogue-{args.pair}.wav"
    partial = final.with_suffix(".partial.wav")
    sf.write(partial, np.concatenate(chunks), 48000, subtype="PCM_16")
    partial.replace(final)
    mp3 = output / f"dialogue-{args.pair}.mp3"
    partial_mp3 = mp3.with_suffix(".partial.mp3")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-i",
            str(final),
            "-af",
            "loudnorm=I=-16:TP=-1.5:LRA=11",
            "-ar",
            "48000",
            "-c:a",
            "libmp3lame",
            "-b:a",
            "128k",
            str(partial_mp3),
        ],
        check=True,
    )
    partial_mp3.replace(mp3)
    write_json(
        output / f"dialogue-{args.pair}.json",
        {
            **identity,
            "voices": voices,
            "human_approved": False,
            "production_changed": False,
            "reference_voice_cloned": False,
            "lines": timeline,
            "duration": cursor / 48000,
        },
    )
    print(json.dumps({"file": str(mp3), "seconds": cursor / 48000, "voices": voices}, ensure_ascii=True))


if __name__ == "__main__":
    main()
