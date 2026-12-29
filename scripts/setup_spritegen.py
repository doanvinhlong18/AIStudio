"""Install a verified sprite-gen release into a project-owned, isolated environment."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def install(archive=None):
    manifest = json.loads((ROOT / "tools/spritegen-manifest.json").read_text())
    runtime = ROOT / ".runtime"
    runtime.mkdir(exist_ok=True)
    package = Path(archive) if archive else runtime / f"spritegen-{manifest['revision']}.zip"
    if not package.is_file():
        partial = package.with_suffix(".download")
        with urllib.request.urlopen(manifest["url"], timeout=120) as response, partial.open("wb") as out:
            while chunk := response.read(1024 * 1024):
                out.write(chunk)
        if hashlib.sha256(partial.read_bytes()).hexdigest() != manifest["sha256"]:
            raise ValueError("sprite-gen archive checksum mismatch")
        partial.replace(package)
    if hashlib.sha256(package.read_bytes()).hexdigest() != manifest["sha256"]:
        raise ValueError("sprite-gen archive checksum mismatch")
    env_dir = runtime / "spritegen-venv"
    python = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(env_dir)], env=env, check=True)
    stamp = env_dir / "studio-install.json"
    identity = {
        **manifest,
        "dependencies": hashlib.sha256((ROOT / "requirements-spritegen.lock").read_bytes()).hexdigest(),
    }
    if stamp.is_file() and json.loads(stamp.read_text()) == identity:
        subprocess.run([str(python), "-m", "pip", "check"], env=env, check=True)
        print("sprite-gen already installed and verified.")
        return
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            str(ROOT / "requirements-spritegen.lock"),
        ],
        env=env,
        check=True,
    )
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "--no-deps",
            "--no-build-isolation",
            str(package),
        ],
        env=env,
        check=True,
    )
    subprocess.run([str(python), "-m", "pip", "check"], env=env, check=True)
    stamp.write_text(json.dumps(identity, indent=2), encoding="utf-8")
    print(f"sprite-gen {manifest['version']} installed in {env_dir}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--archive", type=Path, help="Reuse an already downloaded, checksum-verified archive")
    install(parser.parse_args().archive)
