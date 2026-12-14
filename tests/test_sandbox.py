"""End-to-end check against a fake AWS account served by moto. Skipped unless moto is installed."""
import collections
import json
import os
import sys
from pathlib import Path

import pytest

pytest.importorskip("moto")
pytest.importorskip("freezegun")
pytest.importorskip("aws_waste_hunter")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tests/sandbox"))
sys.path.insert(0, str(ROOT / "skills/aws-waste-hunter/scripts"))
import moto_sandbox as sb  # noqa: E402
import render_dashboard as rd  # noqa: E402
import render_report as rr  # noqa: E402


def test_scan_env_never_inherits_real_credentials(monkeypatch, tmp_path):
    monkeypatch.setenv("AWS_PROFILE", "prod")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAREALKEY")
    env = sb.scan_env("http://127.0.0.1:1", tmp_path)
    assert "AWS_PROFILE" not in env and env["AWS_ACCESS_KEY_ID"] == "testing"
    assert env["AWS_ENDPOINT_URL"].startswith("http://127.0.0.1")
    assert env["AWS_SHARED_CREDENTIALS_FILE"] == os.devnull and env["AWS_CONFIG_FILE"] == os.devnull


@pytest.fixture(scope="module")
def report(tmp_path_factory):
    out = tmp_path_factory.mktemp("sb") / "report.json"
    assert sb.main(["--out", str(out)]) == 0
    return json.loads(out.read_text())


def test_every_seeded_check_is_found_and_decoys_are_not(report):
    counts = collections.Counter(f["check_id"] for f in report["findings"])
    assert dict(counts) == sb.EXPECTED
    assert report["errors"] == [] and report["accounts"] == ["123456789012"]
    names = {f["resource_id"] for f in report["findings"]}
    assert "prod-web-alb" not in names and "/aws/lambda/healthy" not in names


def test_total_is_the_sum_and_renders_in_both_outputs(report, tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps(report))
    data = rd.load_report(p)
    c = rd.compute(data)
    assert c["total"] == pytest.approx(sum(f["estimated_savings_usd"] or 0 for f in report["findings"]))
    html = rr.render_report_html(data, c)
    assert rd.money(c["total"]) in html
