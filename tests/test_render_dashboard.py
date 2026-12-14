import importlib.util
import json
import re
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "skills" / "aws-waste-hunter" / "scripts" / "render_dashboard.py"
FIX = Path(__file__).resolve().parent / "fixtures"

spec = importlib.util.spec_from_file_location("render_dashboard", SCRIPT)
rd = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rd)


def load(name):
    return rd.load_report(FIX / f"{name}.json")


def render(name):
    data = load(name)
    c = rd.compute(data)
    return data, c, rd.render_html(data, c), rd.render_md(data, c)


def test_total_is_summed_from_findings_and_null_is_not_zero_cost():
    _, c, page, md = render("normal")
    assert c["total"] == 112.93
    assert "$112.93" in page and "$112.93" in md
    assert "n/a" in page  # logs-no-retention has null savings


def test_findings_sorted_by_savings_desc():
    _, c, _, _ = render("normal")
    sav = [f["estimated_savings_usd"] or 0 for f in c["findings"]]
    assert sav == sorted(sav, reverse=True)


def test_check_list_comes_from_data_not_hardcoded():
    data = load("normal")
    data["findings"].append({**data["findings"][0], "check_id": "future-check-9"})
    c = rd.compute(data)
    assert "future-check-9" in c["by_check"]


def test_empty_report():
    _, c, page, md = render("empty")
    assert c["total"] == 0 and "No waste found" in page and "$0.00" in md
    assert not c["show_note"]


def test_errors_are_surfaced_with_understatement_warning():
    _, _, page, md = render("errors")
    assert "AccessDenied" in page and "NOT fully scanned" in page
    assert "could not complete" in md


def test_total_mismatch_flagged_and_sum_shown():
    _, c, page, _ = render("mismatch")
    assert c["total_mismatch"] and c["total"] == 112.93
    assert "differs from the sum" in page and "$9,999.00" in page


def test_helyx_note_only_above_threshold():
    assert render("normal")[1]["show_note"] is True
    assert "helyxit.com" in render("normal")[2]
    assert "helyxit.com" not in render("empty")[2]
    assert "helyxit.com" not in render("errors")[2]  # 72.85 < 100


def test_injection_payload_is_escaped_everywhere():
    _, _, page, md = render("injection")
    assert "<script>" not in page
    assert "<img" not in page  # the Helyx icon is a CSS mask; report data never adds images
    assert "&lt;script&gt;" in page
    assert "{{ROWS}}" in page  # literal text survives, was not re-substituted
    assert page.count("<tbody>") == 1
    assert "`aws ec2" not in md  # backticks neutralised in markdown cells


def test_html_loads_no_external_resources():
    for name in ("normal", "empty", "errors", "injection"):
        page = render(name)[2]
        assert not re.search(r"(src|href)\s*=\s*[\"'](?!https://helyxit\.com)https?://", page)
        assert not re.search(r"url\(\s*[\"']?https?:", page)
        assert "<script" not in page.replace("&lt;script", "")
        assert "Content-Security-Policy" in page


def test_rejects_malformed_reports(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("[]")
    with pytest.raises(rd.ReportError):
        rd.load_report(bad)
    bad.write_text(json.dumps({"findings": []}))
    with pytest.raises(rd.ReportError):
        rd.load_report(bad)
    with pytest.raises(rd.ReportError):
        rd.load_report(tmp_path / "missing.json")


def test_cli_writes_private_files(tmp_path, capsys):
    out = tmp_path / "r.html"
    md = tmp_path / "r.md"
    assert rd.main([str(FIX / "normal.json"), "--html", str(out), "--md", str(md)]) == 0
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert stat.S_IMODE(md.stat().st_mode) == 0o600
    assert rd.main([str(tmp_path / "nope.json"), "--html", str(out)]) == 2


def test_check_with_only_null_savings_shows_na_not_zero():
    _, c, page, md = render("normal")
    assert c["by_check"]["logs-no-retention"]["known"] == 0
    assert "| logs-no-retention | 1 | n/a |" in md


# ---- Design rules (Helyx "17 polish rules" + taste-skill), checked on the template CSS ----
TEMPLATE_CSS = (ROOT / "skills/aws-waste-hunter/assets/dashboard.template.html").read_text(encoding="utf-8")
STYLE = re.search(r"<style>(.*?)</style>", TEMPLATE_CSS, re.S).group(1)


def test_brand_icon_embedded_and_offline():
    page = render("normal")[2]
    assert "data:image/png;base64," in page and "Helyx IT" in page


def test_colours_only_from_tokens():
    assert not re.search(r"#[0-9a-fA-F]{3,8}\b", STYLE), "hex colours are not allowed, use tokens"


def test_focus_ring_kept_and_motion_respected():
    assert ":focus-visible" in STYLE
    assert not re.search(r"outline\s*:\s*(none|0)\b", STYLE)
    assert "prefers-reduced-motion" in STYLE


def test_only_transform_and_opacity_animate():
    for m in re.finditer(r"transition\s*:\s*([a-z-]+)", STYLE):
        assert m.group(1) in {"transform", "opacity"}, m.group(1)
    assert not re.search(r"@keyframes[^{]+\{[^}]*(width|height|left|top|box-shadow)\s*:", STYLE)


def test_text_never_thin_or_tiny():
    for m in re.finditer(r"font-weight\s*:\s*(\d+)", STYLE):
        assert int(m.group(1)) >= 400
    for m in re.finditer(r"font-size\s*:\s*(\d+)px", STYLE):
        assert int(m.group(1)) >= 14
    assert "font:400 16px" in STYLE  # body text is 16px


def test_slashed_zero_and_no_vh_and_nowrap_chips():
    assert "slashed-zero" in STYLE
    assert not re.search(r"\d\s*vh\b", STYLE)
    assert "white-space:nowrap" in STYLE


def test_no_horizontal_scroll_guards():
    assert "overflow-wrap:anywhere" in STYLE and "overflow-x:clip" in STYLE


def test_gradients_are_eased_and_shadows_tinted():
    grads = re.findall(r"radial-gradient\([^;]*", STYLE)
    assert grads
    for g in grads:
        assert g.count("var(--glow-") >= 4, "gradients need 4+ stops"
    assert not re.search(r"box-shadow\s*:[^;}]*(rgba?\(0|#000|black)", STYLE)
    assert "--shadow-tint" in STYLE


def test_status_is_said_in_words():
    page = render("errors")[2]
    assert "Not scanned" in page and "did not complete" in page
    assert "high confidence" in render("normal")[2]


def test_highlight_sticks_out():
    assert "box-decoration-break:clone" in STYLE and re.search(r"mark\{[^}]*margin:0 -", STYLE)
