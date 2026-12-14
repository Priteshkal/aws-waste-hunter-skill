#!/usr/bin/env python3
"""Render a full, detailed A4 PDF report from an aws-waste-hunter JSON report.

Builds a print-first HTML document (same design tokens as the dashboard), then asks a locally
installed Chrome, Chromium, Edge or Brave to print it to PDF. No Python dependencies. Nothing is
uploaded; every figure is computed by render_dashboard.compute(), never by a model.

Usage: render_report.py REPORT.json [--pdf OUT.pdf] [--html OUT.html]
Exit codes: 0 PDF written, 2 bad report, 3 no browser found (the HTML is still written).
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import render_dashboard as rd  # noqa: E402

e, money, _num = rd.e, rd.money, rd._num
ASSETS = Path(__file__).resolve().parent.parent / "assets"
TEMPLATE = ASSETS / "report.template.html"

# Plain-language guidance per check. Text only: no commands are built from report data.
ADVICE: dict[str, dict[str, str]] = {
    "ebs-unattached": {
        "title": "Unattached EBS volumes",
        "what": "Volumes in the available state, attached to nothing, billed every month.",
        "risk": "Deleting loses the data if this is the only copy. Take a snapshot first and confirm the owner.",
        "effort": "Low"},
    "ebs-gp2-to-gp3": {
        "title": "gp2 volumes that could be gp3",
        "what": "In-use gp2 volumes. gp3 costs about 20% less at the same size.",
        "risk": "Low. The change is online and needs no detach. Check very busy volumes for IOPS or throughput needs.",
        "effort": "Low"},
    "eip-unassociated": {
        "title": "Unassociated Elastic IPs",
        "what": "Public IPv4 addresses allocated but not in use, billed hourly.",
        "risk": "Releasing is permanent. Check DNS records and partner allowlists first.",
        "effort": "Low"},
    "logs-no-retention": {
        "title": "Log groups that never expire",
        "what": "CloudWatch log groups with no retention period, so storage grows forever.",
        "risk": "A shorter period deletes old logs. Choose with whoever owns compliance. No savings figure is claimed.",
        "effort": "Low"},
    "nat-idle": {
        "title": "Idle NAT gateways",
        "what": "Gateways that moved 0 bytes in 7 days, billed hourly even when idle.",
        "risk": "Private subnets lose outbound internet if a route still points here. It may be a failover standby.",
        "effort": "Medium"},
    "lb-idle": {
        "title": "Idle load balancers",
        "what": "Application or network load balancers with no traffic in 7 days.",
        "risk": "It may be seasonal or for disaster recovery. Confirm the owner and DNS before removing.",
        "effort": "Medium"},
}
GENERIC = {"title": "", "what": "A check newer than this report template. Read each finding's reason below.",
           "risk": "Review the resource and its owner before acting.", "effort": "Review"}


def advice(check_id: str) -> dict[str, str]:
    a = dict(ADVICE.get(check_id, GENERIC))
    a["title"] = a["title"] or check_id
    return a


def _tokens() -> str:
    css = rd.TEMPLATE.read_text(encoding="utf-8")
    start = css.index(":root{color-scheme")
    return css[start:css.index("*{box-sizing")]


def _kpis(data: dict[str, Any], c: dict[str, Any]) -> str:
    errs = data["errors"]
    return "".join([
        rd._kpi(money(c["total"]), "Estimated savings per month"),
        rd._kpi(money(round(c["total"] * 12, 2)), "Estimated savings per year"),
        rd._kpi(len(c["findings"]), "Findings"),
        rd._kpi(len(errs), "Checks that did not run" if errs else "Check errors", bad=bool(errs))])


def _start_here(c: dict[str, Any]) -> str:
    top = [f for f in c["findings"] if (_num(f.get("estimated_savings_usd")) or 0) > 0][:5]
    if not top:
        return ""
    rows = []
    for i, f in enumerate(top, 1):
        a = advice(f["check_id"])
        rows.append(
            f'<li><span class="rank">{i}</span><div><b class="mono">{e(f["resource_id"])}</b> '
            f'<span class="amt">{money(f.get("estimated_savings_usd"))} a month</span>'
            f'<p>{e(f["reason"])} ({e(f["region"])}, {e(f.get("confidence"))} confidence)</p>'
            f'<p class="risk"><b>Before you act:</b> {e(a["risk"])}</p></div></li>')
    return (f'<section class="start"><h2>Where to start</h2><p class="sub">The {len(top)} largest estimated savings. '
            f'Together {money(round(sum(_num(f.get("estimated_savings_usd")) or 0 for f in top), 2))} a month.</p>'
            f'<ol class="start">{"".join(rows)}</ol></section>')


def _findings(data: dict[str, Any], c: dict[str, Any]) -> str:
    if not c["findings"]:
        incomplete = bool(data["errors"])
        title = "Nothing flagged by the checks that ran" if incomplete else "No waste found by these checks"
        body = "Some checks did not complete, so this is not a clean result." if incomplete else "Nothing was flagged."
        return ('<section class="break"><h2>Findings</h2><div class="empty">'
                f"<b>{title}</b>{body} Architecture, commitments and right-sizing are not covered.</div></section>")
    multi = len(data["accounts"]) > 1
    groups = []
    for check, agg in c["by_check"].items():
        a = advice(check)
        items = [f for f in c["findings"] if str(f["check_id"]) == check]
        rows = []
        for f in items:
            sav = _num(f.get("estimated_savings_usd"))
            where = f'{e(f["region"])}' + (f' · account {e(f.get("account_id"))}' if multi else "")
            rec = (f'<p class="rec"><b>Suggested next step:</b> {e(f["recommendation"])}</p>'
                   if f.get("recommendation") else "")
            rows.append(
                f'<tr><td class="res"><code>{e(f["resource_id"])}</code><p>{e(f["reason"])}</p>{rec}</td>'
                f'<td class="nw">{where}</td>'
                f'<td><span class="chip {e(f.get("confidence"))}">{e(f.get("confidence"))}</span></td>'
                f'<td class="r num">{money(f.get("monthly_cost_usd"))}</td>'
                f'<td class="r num money{"" if sav is not None else " na"}">{money(sav)}</td></tr>')
        total = money(agg["savings"] if agg["known"] else None)
        groups.append(
            f'<div class="group"><div class="ghead"><h3>{e(a["title"])} <code>{e(check)}</code></h3>'
            f'<span class="gsum num">{int(agg["count"])} finding{"s" if agg["count"] != 1 else ""} · {total} a month</span></div>'
            f'<p class="what">{e(a["what"])}</p><p class="risk"><b>Before you act:</b> {e(a["risk"])}</p>'
            '<table><thead><tr><th>Resource</th><th>Where</th><th>Confidence</th><th class="r">Cost/mo</th>'
            f'<th class="r">Savings/mo</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    return f'<section class="break"><h2>All findings</h2>{"".join(groups)}</section>'


def _errors(data: dict[str, Any]) -> str:
    if not data["errors"]:
        return ""
    items = "".join(
        f'<li><b>Not scanned:</b> <code>{e(x.get("check_id"))}</code> in {e(x.get("region"))} '
        f'(account {e(x.get("account_id"))}). {e(x.get("message"))}</li>' for x in data["errors"])
    return (f'<section><h2>Checks that did not complete</h2><div class="notice err"><ul>{items}</ul>'
            "<p>These areas were NOT fully scanned, so the totals in this report may be understated. "
            "Fix the cause (usually a missing read-only permission) and scan again.</p></div></section>")


def _method(data: dict[str, Any], c: dict[str, Any]) -> str:
    pricing = "".join(f"<tr><td>{e(r)}</td><td>{e(s)}</td></tr>" for r, s in sorted(data["pricing_sources"].items()))
    accounts = ", ".join(f"<code>{e(a)}</code>" for a in data["accounts"]) or "n/a"
    note = (f'<h3>What automation cannot see</h3><p>Commitment strategy (Savings Plans, Reserved Instances), '
            "architecture, data-transfer design and workload right-sizing need a human review. "
            f'Helyx IT can help: <a href="{rd.HELYX_URL}">{rd.HELYX_URL.removeprefix("https://")}</a>.</p>'
            if c["show_note"] else "")
    mismatch = (f'<p class="notice neutral">The scanner reported a total of {money(c["reported_total"])} but the '
                f'findings add up to {money(c["total"])}. This report uses the sum of the findings.</p>'
                if c["total_mismatch"] else "")
    return (
        '<section class="break"><h2>How to read this report</h2>'
        "<h3>Estimates, not quotes</h3><p>Savings are calculated from AWS list prices at the time of the scan. "
        "Your real bill depends on discounts, credits and usage. Use these figures to decide what to look at "
        "first, not as a forecast.</p>"
        "<h3>Confidence</h3><p><b>High:</b> the resource state alone proves the finding (for example an unattached "
        "volume). <b>Medium:</b> based on seven days of metrics, so a rare or seasonal workload can look idle. "
        "<b>Low:</b> worth a look, but no savings figure is claimed.</p>"
        "<h3>What was scanned</h3>"
        f"<p>Accounts: {accounts}. Regions: {len(data['regions'])}. The scan only calls Describe, List and Get "
        "APIs, so it cannot change the account.</p>"
        f"{mismatch}{note}"
        '<h3>Pricing source by region</h3><table class="plain"><thead><tr><th>Region</th><th>Pricing</th></tr></thead>'
        f"<tbody>{pricing}</tbody></table></section>")


def render_report_html(data: dict[str, Any], c: dict[str, Any], generated: str | None = None) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    head, lede = rd.headline(data, c)
    head = head if "<mark" in head else e(head)
    accounts = data["accounts"]
    who = (f'Account <b class="mono">{e(accounts[0])}</b>' if len(accounts) == 1
           else f"<b>{len(accounts)}</b> accounts")
    now = datetime.now()
    meta = f'<li>{who}</li><li><b>{len(data["regions"])}</b> regions</li><li>{e(generated or f"{now.day} {now:%b %Y}")}</li>'
    repl = {
        "TOKENS": _tokens(), "ICON": rd.icon_uri(), "HEAD": head, "LEDE": e(lede), "META": meta,
        "KPIS": _kpis(data, c), "CHECKS": rd._checks(c), "START": _start_here(c),
        "FINDINGS": _findings(data, c), "ERRORS": _errors(data), "METHOD": _method(data, c),
        "GENERATED": e(generated or f"{now.day} {now:%b %Y}")}
    return re.sub(r"\{\{(\w+)\}\}", lambda m: repl.get(m.group(1), m.group(0)), template)


def find_browser() -> str | None:
    env = os.environ.get("CHROME_PATH")
    if env and Path(env).exists():
        return env
    mac = ["/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
           "/Applications/Chromium.app/Contents/MacOS/Chromium",
           "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
           "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"]
    win = [os.path.join(os.environ.get(v, ""), p) for v in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
           for p in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe")]
    for p in mac + win:
        if p and Path(p).exists():
            return p
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        found = shutil.which(name)
        if found:
            return found
    return None


def print_pdf(html_path: Path, pdf_path: Path) -> bool:
    browser = find_browser()
    if not browser:
        return False
    with tempfile.TemporaryDirectory() as profile:
        cmd = [browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--no-sandbox",
               f"--user-data-dir={profile}", "--virtual-time-budget=5000",
               f"--print-to-pdf={pdf_path}", html_path.resolve().as_uri()]
        try:
            subprocess.run(cmd, capture_output=True, timeout=120, check=False)
        except (OSError, subprocess.SubprocessError):
            return False
    return pdf_path.exists() and pdf_path.stat().st_size > 1000


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("report", type=Path)
    p.add_argument("--pdf", type=Path, default=Path("waste-report.pdf"))
    p.add_argument("--html", type=Path, help="keep the print HTML here (default: temporary file)")
    args = p.parse_args(argv)
    try:
        data = rd.load_report(args.report)
    except rd.ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    c = rd.compute(data)
    page = render_report_html(data, c)
    html_path = args.html or Path(tempfile.mkstemp(suffix=".html", prefix="waste-report-")[1])
    rd.write_private(html_path, page)
    ok = print_pdf(html_path, args.pdf)
    if not args.html:
        html_path.unlink(missing_ok=True)
    if not ok:
        print("PDF skipped: no Chrome, Chromium, Edge or Brave found (set CHROME_PATH to use another). "
              "Open waste-report.html in a browser and use Print > Save as PDF instead.", file=sys.stderr)
        return 3
    os.chmod(args.pdf, 0o600)
    print(f"PDF written to {args.pdf}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
