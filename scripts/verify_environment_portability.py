"""Test an uncommitted clean source export; never commit or pretend it is a remote clone."""

import json
import os
import shutil
import subprocess
import sys
import uuid

from studio.settings import ROOT


def main():
    target = ROOT / ".runtime/environment-clean-source" / uuid.uuid4().hex
    target = target.resolve()
    if not target.is_relative_to((ROOT / ".runtime").resolve()) or target.exists():
        raise ValueError("Unexpected clean-export target")
    command = ["git", "-c", f"safe.directory={ROOT.as_posix()}", "-C", str(ROOT)]
    result = subprocess.run(command + ["ls-files", "--cached", "--others", "--exclude-standard", "-z"], capture_output=True, check=True)
    files = [name for name in result.stdout.decode("utf-8").split("\0") if name]
    target.mkdir(parents=True)
    for name in files:
        source = (ROOT / name).resolve()
        if not source.is_relative_to(ROOT.resolve()) or not source.is_file():
            raise ValueError("Non-portable source path")
        destination = target / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    # A fresh nested repository makes .gitignore evaluation independent of the outer ignored test folder.
    subprocess.run(["git", "init", "--quiet", "--initial-branch=main", str(target)], check=True)
    env = dict(os.environ)
    env["PYTHONPATH"] = str(target / "backend")
    env["CODEX_HOME"] = str(target / ".runtime/empty-codex-home")
    env["PYTHONUTF8"] = "1"
    checks = [
        ["-c", "import studio,pathlib; assert pathlib.Path(studio.__file__).resolve().is_relative_to(pathlib.Path.cwd().resolve()); print('Imported copied project source')"],
        ["scripts/audit_project_skills.py"],
        ["scripts/environment_pipeline.py", "validate-skills"],
        ["scripts/verify_environments.py"],
    ]
    results = []
    for args in checks:
        checked = subprocess.run([sys.executable, *args], cwd=target, env=env, capture_output=True, text=True, encoding="utf-8", timeout=90)
        if checked.returncode:
            raise RuntimeError(checked.stderr[-3000:] + checked.stdout[-3000:])
        results.append({"command": "python " + " ".join(args[:2]), "passed": True})
    report = {"passed": True, "mode": "clean-source-export-with-empty-codex-home", "files": len(files),
              "checks": results, "global_skills_required": False, "copied_env_credentials": False,
              "used_existing_pinned_python_dependencies": True, "remote_clone_tested": False,
              "committed": False, "pushed": False,
              "limitation": "Uncommitted working-tree export tested; actual remote clone requires the user to commit/push these changes first."}
    report_path = ROOT / ".runtime/environment-clean-source/report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
