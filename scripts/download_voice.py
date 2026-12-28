"""Download and verify the pinned Piper voice; reuse verified local files."""

import argparse
import hashlib
import json
import shutil
import time
import urllib.request
from pathlib import Path
from studio.settings import ROOT, settings


def file_sha256(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def verified(path, record):
    return path.is_file() and path.stat().st_size == record["size"] and file_sha256(path) == record["sha256"]


def install_voice(config, *, check=False, force=False):
    manifest = json.loads((ROOT / "models/voice-manifest.json").read_text(encoding="utf-8"))
    if config.piper_model_revision != manifest["revision"]:
        raise ValueError("Configured voice revision differs from models/voice-manifest.json")
    targets = {
        "model": config.piper_model,
        "config": Path(str(config.piper_model) + ".json"),
        "card": config.piper_model.parent / "MODEL_CARD.txt",
    }
    records = []
    for record in manifest["files"]:
        target = targets[record["target"]]
        if verified(target, record) and not force:
            print(f"Verified, reuse: {target.name}", flush=True)
        elif check:
            raise ValueError(f"Missing or invalid voice file: {target}. Run scripts/download_voice.py.")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            partial = target.with_suffix(target.suffix + ".download")
            url = manifest["base_url"] + "/" + record["source"]
            for attempt in range(3):
                try:
                    print(f"Downloading {record['source']} ({record['size']:,} bytes)...", flush=True)
                    request = urllib.request.Request(url, headers={"User-Agent": "AIStudio/0.1"})
                    with (
                        urllib.request.urlopen(request, timeout=60) as response,
                        partial.open("wb") as output,
                    ):
                        shutil.copyfileobj(response, output, length=1024 * 1024)
                    if not verified(partial, record):
                        raise ValueError(
                            f"Checksum mismatch for {record['source']}; existing model preserved"
                        )
                    partial.replace(target)
                    break
                except (OSError, ValueError):
                    if attempt == 2:
                        raise
                    time.sleep(2**attempt)
        records.append({"file": target.name, "sha256": record["sha256"], "size": record["size"]})
    if not check:
        provenance = {
            "source": manifest["base_url"],
            "revision": manifest["revision"],
            "dataset_license": manifest["dataset_license"],
            "files": records,
        }
        (config.piper_model.parent / "provenance.json").write_text(
            json.dumps(provenance, indent=2), encoding="utf-8"
        )
    return records


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Verify existing files without network access")
    parser.add_argument("--force", action="store_true", help="Download again even if local files verify")
    args = parser.parse_args()
    if args.check and args.force:
        parser.error("--check and --force cannot be combined")
    install_voice(settings(), check=args.check, force=args.force)
    print("Voice files verified. Listen to a sample before approving the voice.")


if __name__ == "__main__":
    main()
