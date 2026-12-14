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
    assert "<script>" not in page and "<img" not in page
    assert "&lt;script&gt;" in page
    assert "{{ROWS}}" in page  # literal text survives, was not re-substituted
    assert page.count("<tbody>") == 2
    assert "`aws ec2" not in md  # backticks neutralised in markdown cells


def test_html_loads_no_external_resources():
    for name in ("normal", "empty", "errors", "injection"):
        page = render(name)[2]
        assert not re.search(r"(src|href)\s*=\s*[\"'](?!https://helyxit\.com)https?://", page)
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
