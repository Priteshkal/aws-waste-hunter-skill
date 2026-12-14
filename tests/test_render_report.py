"""Tests for the PDF report's print HTML (the PDF step itself needs a browser and is skipped in CI)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skills/aws-waste-hunter/scripts"))
import render_dashboard as rd  # noqa: E402
import render_report as rr  # noqa: E402

FIX = ROOT / "tests/fixtures"


def page(name: str) -> str:
    data = rd.load_report(FIX / name)
    return rr.render_report_html(data, rd.compute(data), generated="1 Jan 2026")


def test_all_fixtures_render_without_leftover_placeholders():
    for name in ("normal", "empty", "errors", "mismatch"):
        assert "{{" not in page(f"{name}.json")


def test_full_example_has_every_section():
    data = rd.load_report(ROOT / "examples/full-report.json")
    html = rr.render_report_html(data, rd.compute(data))
    for needle in ("Where to start", "All findings", "Checks that did not complete", "How to read this report",
                   "Before you act", "Suggested next step", "Pricing source by region", "account 4444"):
        assert needle in html


def test_injection_is_escaped_in_pdf_html():
    html = page("injection.json")
    assert "<script" not in html.lower().replace("script-src", "")
    assert "onerror=" not in html.replace("&quot;", "").replace("onerror=", "onerror=", 1) or "&lt;" in html
    assert "<img" not in html


def test_unknown_check_gets_generic_advice():
    assert rr.advice("brand-new-check")["title"] == "brand-new-check"


def test_clean_scan_says_so_and_incomplete_scan_does_not():
    assert "No waste found" in page("empty.json")
    data = rd.load_report(ROOT / "examples/incomplete-report.json")
    html = rr.render_report_html(data, rd.compute(data))
    head, _ = rd.headline(data, rd.compute(data))
    assert head == "Scan incomplete" and "No waste found" not in html


def test_csp_and_print_rules():
    html = page("normal.json")
    assert "default-src 'none'" in html and "@page" in html and "counter(pages)" in html


def test_headline_is_deterministic_and_matches_total():
    data = rd.load_report(FIX / "normal.json")
    c = rd.compute(data)
    head, _ = rd.headline(data, c)
    assert rd.money(c["total"]) in head


def test_pdf_written_when_browser_present(tmp_path):
    if not rr.find_browser():
        pytest.skip("no Chromium-family browser")
    out = tmp_path / "r.pdf"
    assert rr.main([str(ROOT / "examples/full-report.json"), "--pdf", str(out)]) == 0
    assert out.read_bytes()[:4] == b"%PDF"
