"""Packaging checks: plugin manifests, agent fallbacks, and that the skill works when copied elsewhere."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills/aws-waste-hunter"


def load(p):
    return json.loads((ROOT / p).read_text())


def test_plugin_and_marketplace_agree():
    plugin, market = load(".claude-plugin/plugin.json"), load(".claude-plugin/marketplace.json")
    assert re.fullmatch(r"[a-z0-9-]+", plugin["name"])
    entry = market["plugins"][0]
    assert entry["name"] == plugin["name"] and entry["version"] == plugin["version"]
    assert (ROOT / entry["source"]).resolve() == ROOT
    assert (ROOT / plugin["skills"]).is_dir()


def test_fallbacks_point_at_real_files_and_keep_the_hard_rules():
    for rel in ("AGENTS.md", ".cursor/rules/aws-waste-hunter.mdc"):
        text = (ROOT / rel).read_text()
        assert "skills/aws-waste-hunter/SKILL.md" in text
        for rule in ("change", "data", "dollar", "credentials"):
            assert rule in text.lower(), (rel, rule)
        for path in re.findall(r"`(skills/[^`\s]+\.(?:py|md))`", text):
            assert (ROOT / path).exists(), (rel, path)
    mdc = (ROOT / ".cursor/rules/aws-waste-hunter.mdc").read_text()
    assert mdc.startswith("---\n") and "description:" in mdc and "alwaysApply: false" in mdc


def test_readme_install_routes_match_reality():
    readme = (ROOT / "README.md").read_text()
    assert "npx skills add Priteshkal/aws-waste-hunter-skill" in readme
    assert "/plugin install aws-waste-hunter@helyx-it" in readme
    assert load(".claude-plugin/marketplace.json")["name"] == "helyx-it"


def test_skill_is_relocatable(tmp_path):
    """An installed copy (no repo around it) must still render both outputs."""
    dest = tmp_path / "skills" / "aws-waste-hunter"
    shutil.copytree(SKILL, dest, ignore=shutil.ignore_patterns("evals", "__pycache__"))
    out = tmp_path / "d.html"
    r = subprocess.run([sys.executable, "-I", str(dest / "scripts/render_dashboard.py"),
                        str(ROOT / "examples/full-report.json"), "--html", str(out)],
                       capture_output=True, text=True, cwd=tmp_path)
    assert r.returncode == 0, r.stderr
    assert "$347.01" in out.read_text()
    assert subprocess.run([sys.executable, "-I", str(dest / "scripts/preflight.py")],
                          capture_output=True, text=True, cwd=tmp_path).returncode in (0, 1, 2)
