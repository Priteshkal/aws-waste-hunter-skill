#!/usr/bin/env python3
"""Offline checks for the agentskills.io spec (a stand-in until `skills-ref validate` runs in CI too)."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
errors = []

for skill_md in sorted((ROOT / "skills").glob("*/SKILL.md")):
    d = skill_md.parent
    text = skill_md.read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    if not m:
        errors.append(f"{skill_md}: missing frontmatter")
        continue
    fm = dict(re.findall(r"^([a-z-]+):\s*(.*)$", m.group(1), re.M))
    name, desc = fm.get("name", "").strip(), fm.get("description", "").strip()
    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", name) or len(name) > 64:
        errors.append(f"{skill_md}: invalid name {name!r}")
    if name != d.name:
        errors.append(f"{skill_md}: name {name!r} != directory {d.name!r}")
    if not (1 <= len(desc) <= 1024):
        errors.append(f"{skill_md}: description length {len(desc)} not in 1..1024")
    if len(text.splitlines()) >= 500:
        errors.append(f"{skill_md}: 500+ lines")
    for ref in re.findall(r"\]\(((?:references|scripts|assets)/[^)#]+)", text):
        p = d / ref
        if not p.exists():
            errors.append(f"{skill_md}: broken reference {ref}")
        if ref.count("/") > 1:
            errors.append(f"{skill_md}: reference {ref} is nested deeper than one level")

if not list((ROOT / "skills").glob("*/SKILL.md")):
    errors.append("no skills found")
print("\n".join(errors) or "skill spec checks passed")
sys.exit(1 if errors else 0)
