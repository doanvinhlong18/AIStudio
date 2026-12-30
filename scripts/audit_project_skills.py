"""Verify project skill discovery, vendored integrity and clone portability using only stdlib."""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path


def audit(root):
    root = root.resolve()
    manifest = json.loads((root / "tools/skills-manifest.json").read_text(encoding="utf-8"))
    workflow = json.loads((root / "workflows/environment-pipeline.yaml").read_text(encoding="utf-8"))
    checked, errors = [], []
    for base in (root / ".agents/skills", root / "skills"):
        for path in base.rglob("*"):
            if path.is_symlink() or not path.resolve().is_relative_to(root):
                errors.append(f"External/symbolic skill path: {path.relative_to(root).as_posix()}")
        for entry in sorted(base.glob("*/SKILL.md")):
            text = entry.read_text(encoding="utf-8")
            header = re.match(r"^---\s*\n(.*?)\n---", text, re.S)
            if not header or not re.search(r"^name:\s*[\"']?" + re.escape(entry.parent.name), header[1], re.M) or not re.search(r"^description:\s*\S", header[1], re.M):
                errors.append(f"Invalid skill frontmatter: {entry.relative_to(root).as_posix()}")
            for link in re.findall(r"\]\(([^)]+)\)", text):
                if "://" not in link and not link.startswith("#") and "<" not in link:
                    target = (entry.parent / link.split("#")[0]).resolve()
                    if not target.is_relative_to(root) or not target.exists():
                        errors.append(f"Broken/non-project reference in {entry.relative_to(root).as_posix()}: {link}")
            checked.append(entry.relative_to(root).as_posix())
    for phase in workflow["phases"]:
        if not any((root / base / phase["skill"] / "SKILL.md").is_file() for base in (".agents/skills", "skills")):
            errors.append(f"Missing skill for {phase['id']}")
    for vendor in manifest["vendored"]:
        for relative, expected in vendor["sha256"].items():
            path = root / vendor["destination"] / relative
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
                errors.append(f"Vendor hash mismatch: {vendor['name']}/{relative}")
    command = ["git", "-c", f"safe.directory={root.as_posix()}", "-C", str(root), "check-ignore", "--no-index", "--", *checked]
    result = subprocess.run(command, capture_output=True, text=True)
    if result.returncode == 0:
        errors.append("Skill files are ignored: " + result.stdout.strip())
    elif result.returncode != 1:
        errors.append("Cannot verify .gitignore rules: " + result.stderr.strip())
    return {"passed": not errors, "scope": "project", "skills": checked,
            "vendor_revisions": {v["name"]: v["revision"] for v in manifest["vendored"]}, "errors": errors}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    args = parser.parse_args()
    result = audit(args.root)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    raise SystemExit(0 if result["passed"] else 1)
