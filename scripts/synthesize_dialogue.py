"""Generate a validated batch of WAVs using only pinned, local preset voices."""

import argparse
import json
from pathlib import Path

from vieneu_engine import CACHE, load_engine, manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path)
    args = parser.parse_args()
    request = json.loads(args.request.read_text(encoding="utf-8"))
    engine_spec = {k: v for k, v in manifest().items() if k != "presets"}
    allowed = {p["id"] for p in manifest()["presets"]}
    base = Path(request["artifacts_dir"]).resolve()
    for item in request["items"]:
        path = Path(item["path"]).resolve()
        if path.parent != base or path.suffix != ".wav":
            raise ValueError("WAV output must be inside the artifact directory")
        if item["engine"] != engine_spec or item["preset"] not in allowed:
            raise ValueError("Giọng không khớp cấu hình đã khóa; không tự đổi engine/giọng")
    from filelock import FileLock

    CACHE.mkdir(parents=True, exist_ok=True)
    with FileLock(CACHE / "synthesis.lock", timeout=900):
        synthesize(request["items"])


def synthesize(items):
    tts, _ = load_engine()
    import numpy as np
    import soundfile as sf

    for item in items:
        path = Path(item["path"])
        if path.is_file():
            existing, rate = sf.read(path, dtype="float32")
            if (
                rate == 48000
                and existing.ndim == 1
                and existing.size >= 7200
                and np.isfinite(existing).all()
                and np.max(np.abs(existing)) >= 0.001
            ):
                continue
            raise ValueError("File audio cache hỏng; không ghi đè tài nguyên đã xuất")
        np.random.seed(item["seed"])
        audio = np.asarray(tts.infer(item["text"], voice=item["preset"]), dtype=np.float32).reshape(-1)
        if audio.size < 7200 or not np.isfinite(audio).all() or np.max(np.abs(audio)) < 0.001:
            raise ValueError("TTS trả dữ liệu không hợp lệ hoặc im lặng")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".partial.wav")
        sf.write(partial, audio, 48000, subtype="PCM_16")
        partial.replace(path)
        print(json.dumps({"generated": path.name}), flush=True)


if __name__ == "__main__":
    main()
