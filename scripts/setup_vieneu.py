"""Install the optional local dialogue audition engine in its own environment."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-models", action="store_true", help="Only install dependencies")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11):
        parser.error("Use Python 3.11, e.g. .venv/Scripts/python.exe scripts/setup_vieneu.py")
    env_dir = ROOT / ".runtime/vieneu-venv"
    python = env_dir / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"}
    if not python.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(env_dir)], env=env, check=True)
    else:
        subprocess.run(
            [str(python), "-c", "import sys; assert sys.version_info[:2] == (3, 11), 'Python 3.11 required'"],
            env=env,
            check=True,
        )
    subprocess.run(
        [
            str(python),
            "-m",
            "pip",
            "install",
            "--quiet",
            "--disable-pip-version-check",
            "-r",
            str(ROOT / "requirements-vieneu.lock"),
        ],
        env=env,
        check=True,
    )
    subprocess.run([str(python), "-m", "pip", "check"], env=env, check=True)
    if not args.skip_models:
        subprocess.run(
            [str(python), str(ROOT / "scripts/preview_dialogue.py"), "--prepare-models"],
            env=env,
            cwd=ROOT,
            check=True,
        )
    print("VieNeu audition environment ready. Production voice/settings have not changed.")


if __name__ == "__main__":
    main()
