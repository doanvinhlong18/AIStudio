"""Reproducible project setup. Uses only the standard library before creating .venv."""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def npm_command():
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    node = shutil.which("node")
    if not npm or not node:
        raise RuntimeError("Install Node.js 24 LTS (with npm), reopen the terminal, then run setup again.")
    if os.name != "nt":
        return [npm]
    # Execute the JS entrypoint directly so paths with spaces need no shell quoting.
    for prefix in (Path(npm).parent, Path(node).parent):
        entry = prefix / "node_modules/npm/bin/npm-cli.js"
        if entry.is_file():
            return [node, str(entry)]
    raise RuntimeError("Cannot locate npm-cli.js. Use the official Node.js installer or nvm-windows.")


def preflight():
    if sys.version_info[:2] != (3, 11):
        raise RuntimeError(f"Use Python 3.11; current interpreter is {sys.version.split()[0]}.")
    npm = npm_command()
    node_version = subprocess.check_output([shutil.which("node"), "--version"], text=True).strip()
    major = int(node_version.lstrip("v").split(".")[0])
    if not 22 <= major < 27:
        raise RuntimeError(f"Node.js 22–26 required (24 recommended); found {node_version}.")
    missing = [name for name in ("ffmpeg", "ffprobe") if not shutil.which(name)]
    if missing:
        raise RuntimeError(
            f"Missing {', '.join(missing)}. Install FFmpeg and reopen the terminal. See README.md."
        )
    print(f"Prerequisites OK: Python {sys.version.split()[0]}, Node {node_version}, npm, FFmpeg.", flush=True)
    return npm


def configure_env(root, runtime=None):
    target = root / ".env"
    if not target.exists():
        shutil.copyfile(root / ".env.example", target)
    if not runtime:
        return
    content = target.read_text(encoding="utf-8-sig")
    old = re.search(r"^STUDIO_RUNTIME\s*=\s*([^\r\n]*)", content, re.M)
    previous = old[1].strip().strip("\"'") if old else "router"
    line = f"STUDIO_RUNTIME={runtime}"
    content = (
        re.sub(r"^STUDIO_RUNTIME\s*=.*$", line, content, flags=re.M)
        if old
        else content.rstrip() + "\n" + line + "\n"
    )
    if runtime == "native" and previous != "native":
        content = re.sub(r"^STUDIO_CODEX_MODEL\s*=.*$", "STUDIO_CODEX_MODEL=", content, flags=re.M)
    target.write_text(content, encoding="utf-8")


def run(args, env):
    print("\n> " + subprocess.list2cmdline(list(map(str, args))), flush=True)
    subprocess.run(list(map(str, args)), cwd=ROOT, env=env, check=True)


def main():
    parser = argparse.ArgumentParser(
        description="Install locked dependencies, voice model and production dashboard"
    )
    parser.add_argument("--runtime", choices=["native", "router"])
    parser.add_argument("--skip-model", action="store_true")
    parser.add_argument("--skip-browser", action="store_true")
    parser.add_argument("--skip-build", action="store_true")
    parser.add_argument("--skip-spritegen", action="store_true")
    parser.add_argument(
        "--check", action="store_true", help="Check prerequisites only; do not install or change files"
    )
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    npm = preflight()
    if args.check:
        return
    env = {**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "NEXT_TELEMETRY_DISABLED": "1"}
    venv_python = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not venv_python.exists():
        run([sys.executable, "-m", "venv", ROOT / ".venv"], env)
    actual = json.loads(
        subprocess.check_output(
            [str(venv_python), "-c", "import sys,json; print(json.dumps(list(sys.version_info[:2])))"],
            text=True,
        )
    )
    if actual != [3, 11]:
        raise RuntimeError("Existing .venv is not Python 3.11. Use a fresh clone; setup will not delete it.")
    run(
        [venv_python, "-m", "pip", "install", "-r", "requirements-build.lock", "-r", "requirements.lock", "-r", "requirements-r2.lock"], env
    )
    run([venv_python, "-m", "pip", "install", "--no-deps", "--no-build-isolation", "-e", "."], env)
    run([*npm, "ci"], env)
    run([*npm, "run", "contracts"], env)
    configure_env(ROOT, args.runtime)
    if not args.skip_spritegen:
        run([venv_python, "scripts/setup_spritegen.py"], env)
    if not args.skip_browser:
        run([*npm, "run", "renderer:browser"], env)
    if not args.skip_model:
        run([venv_python, "scripts/download_voice.py"], env)
    if not args.skip_build:
        run([*npm, "run", "build"], env)
    run([venv_python, "scripts/doctor.py"], env)
    print("\nSetup complete. Existing .env and production data were preserved.")
    print("Configure .env for 9Router, or run: npm exec -- codex login (native mode).")
    print("Windows: .\\scripts\\start.ps1 -Production")
    print("Other OS: see README.md for the three service commands.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(
            f"\nSetup failed: {exc}\nFix the reported step and rerun; completed downloads are reusable.",
            file=sys.stderr,
        )
        raise SystemExit(1)
