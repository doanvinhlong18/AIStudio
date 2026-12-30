"""Resolve project-local skills without symlinks or machine-specific paths."""

import re

from .settings import ROOT


def skill_path(name, root=ROOT):
    if not re.fullmatch(r"[a-z0-9-]{1,64}", name):
        raise ValueError("Invalid project skill name")
    for base in (root / ".agents/skills", root / "skills"):
        target = base / name / "SKILL.md"
        if target.is_file():
            if target.is_symlink() or not target.resolve().is_relative_to(root.resolve()):
                raise ValueError("Project skills must stay inside the repository")
            return target
    raise ValueError(f"Missing project skill: {name}")
