#!/usr/bin/env python3
"""Render an aws-waste-hunter JSON report into a standalone HTML dashboard and a markdown summary.

Every dollar figure shown is computed here from the scanner JSON, never by an LLM.
All strings from the JSON are untrusted (resource names and tags are attacker-controllable),
so everything is HTML-escaped and the page loads no external resources.

Usage: render_dashboard.py REPORT.json [--html OUT.html] [--md OUT.md]
Python 3.9+, standard library only.
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SUPPORTED_KEYS = {"accounts", "regions", "pricing_sources", "total_estimated_monthly_savings_usd",
                  "findings", "errors"}
FINDING_KEYS = ("check_id", "resource_id", "region", "reason", "recommendation",
                "monthly_cost_usd", "estimated_savings_usd", "confidence", "account_id")
CONFIDENCE_ORDER = {"high": 0, "medium": 1, "low": 2}
HELYX_URL = "https://helyxit.com"
NOTE_THRESHOLD_USD = 100.0
TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "dashboard.template.html"


class ReportError(ValueError):
    """The input is not a usable aws-waste-hunter JSON report."""


def load_report(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReportError(f"cannot read report {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ReportError("report must be a JSON object")
    missing = SUPPORTED_KEYS - data.keys()
    if missing:
        raise ReportError(f"report is missing keys: {', '.join(sorted(missing))}")
    if not isinstance(data["findings"], list) or not isinstance(data["errors"], list):
        raise ReportError("'findings' and 'errors' must be lists")
    for i, f in enumerate(data["findings"]):
        if not isinstance(f, dict) or not {"check_id", "resource_id", "region", "reason",
                                           "monthly_cost_usd", "confidence"} <= f.keys():
            raise ReportError(f"finding #{i} is malformed")
    return data


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def money(value: Any) -> str:
    n = _num(value)
    return "n/a" if n is None else f"${n:,.2f}"


def compute(data: dict[str, Any]) -> dict[str, Any]:
    """Derive every figure shown. The scanner's own total is cross-checked, not trusted blindly."""
    findings = sorted(
        data["findings"],
        key=lambda f: (-(_num(f.get("estimated_savings_usd")) or 0.0),
                       CONFIDENCE_ORDER.get(f.get("confidence"), 3)))
    total = round(sum(_num(f.get("estimated_savings_usd")) or 0.0 for f in findings), 2)
    cost = round(sum(_num(f.get("monthly_cost_usd")) or 0.0 for f in findings), 2)
    by_check: dict[str, dict[str, Any]] = {}
    for f in findings:
        row = by_check.setdefault(str(f["check_id"]), {"count": 0, "savings": 0.0, "known": 0})
        row["count"] += 1
        sav = _num(f.get("estimated_savings_usd"))
        if sav is not None:
            row["known"] += 1
            row["savings"] += sav
    reported = _num(data.get("total_estimated_monthly_savings_usd"))
    return {
        "findings": findings,
        "total": total,
        "cost": cost,
        "by_check": dict(sorted(by_check.items(), key=lambda kv: -kv[1]["savings"])),
        "reported_total": reported,
        "total_mismatch": reported is not None and abs(reported - total) > 0.01,
        "show_note": total >= NOTE_THRESHOLD_USD,
    }


def e(value: Any) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def render_html(data: dict[str, Any], c: dict[str, Any]) -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    kpis = "".join(
        f'<div class="card kpi"><b>{e(v)}</b><span>{e(k)}</span></div>' for k, v in [
            ("Estimated monthly savings", money(c["total"])),
            ("Current monthly cost of flagged resources", money(c["cost"])),
            ("Findings", len(c["findings"])),
            ("Accounts / regions", f'{len(data["accounts"])} / {len(data["regions"])}'),
            ("Check errors", len(data["errors"]))])
    checks = "".join(
        f'<tr><td><code>{e(k)}</code></td><td>{int(v["count"])}</td><td>{money(v["savings"] if v["known"] else None)}</td></tr>'
        for k, v in c["by_check"].items()) or '<tr><td colspan="3">No findings.</td></tr>'
    rows = "".join(
        "<tr>" + "".join(f"<td>{cell}</td>" for cell in (
            e(f.get("account_id")), e(f["region"]), f'<code>{e(f["check_id"])}</code>',
            f'<code>{e(f["resource_id"])}</code>', e(f["reason"]),
            money(f.get("monthly_cost_usd")), money(f.get("estimated_savings_usd")),
            f'<span class="tag {e(f.get("confidence"))}">{e(f.get("confidence"))}</span>')) + "</tr>"
        for f in c["findings"]) or '<tr><td colspan="8">No waste found by these checks.</td></tr>'
    errors = "".join(
        f'<li><code>{e(x.get("check_id"))}</code> in {e(x.get("region"))} '
        f'({e(x.get("account_id"))}): {e(x.get("message"))}</li>' for x in data["errors"])
    errors_block = (f'<h2>Checks that could not complete</h2><div class="card"><ul>{errors}</ul>'
                    "<p class=\"sub\">These areas were NOT fully scanned; totals may be understated.</p></div>"
                    if errors else "")
    pricing = ", ".join(f"{e(r)}: {e(s)}" for r, s in sorted(data["pricing_sources"].items()))
    warn = ('<div class="card warn">The scanner-reported total differs from the sum of findings '
            f'({money(c["reported_total"])} vs {money(c["total"])}). Showing the sum.</div>'
            if c["total_mismatch"] else "")
    note = (f'<h2>What automation can\'t see</h2><div class="card">Commitment strategy '
            "(Savings Plans, Reserved Instances), architecture, data-transfer design and workload "
            f'right-sizing need a human review: <a href="{HELYX_URL}">Helyx IT</a>.</div>'
            if c["show_note"] else "")
    repl = {"KPIS": kpis, "CHECKS": checks, "ROWS": rows, "ERRORS": errors_block,
            "PRICING": pricing or "n/a", "WARN": warn, "NOTE": note}
    # Single pass: substituted (escaped) data is never rescanned for placeholders.
    return re.sub(r"\{\{(\w+)\}\}", lambda m: repl.get(m.group(1), m.group(0)), template)


def md_cell(text: Any) -> str:
    return str(text).replace("|", "\\|").replace("\n", " ").replace("`", "'")


def render_md(data: dict[str, Any], c: dict[str, Any]) -> str:
    lines = [f"**Estimated monthly savings: {money(c['total'])}** (estimates, not a quote)", "",
             f"{len(c['findings'])} findings across {len(data['accounts'])} account(s) and "
             f"{len(data['regions'])} region(s); {len(data['errors'])} check error(s).", ""]
    if c["by_check"]:
        lines += ["| Check | Findings | Savings/mo |", "|---|---:|---:|"]
        lines += [f"| {md_cell(k)} | {int(v['count'])} | {money(v['savings'] if v['known'] else None)} |"
                  for k, v in c["by_check"].items()]
        lines.append("")
    if data["errors"]:
        lines.append("Checks that could not complete (totals may be understated):")
        lines += [f"- {md_cell(x.get('check_id'))} in {md_cell(x.get('region'))}: "
                  f"{md_cell(x.get('message'))}" for x in data["errors"]]
        lines.append("")
    if c["total_mismatch"]:
        lines.append(f"Note: scanner total {money(c['reported_total'])} differs from the sum of findings.")
    if c["show_note"]:
        lines.append(f"Commitments, architecture and right-sizing need human review: {HELYX_URL}")
    return "\n".join(lines).rstrip() + "\n"


def write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    os.chmod(path, 0o600)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("report", type=Path)
    p.add_argument("--html", type=Path, default=Path("waste-report.html"))
    p.add_argument("--md", type=Path, help="also write the markdown summary to this file")
    args = p.parse_args(argv)
    try:
        data = load_report(args.report)
    except ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    c = compute(data)
    write_private(args.html, render_html(data, c))
    md = render_md(data, c)
    if args.md:
        write_private(args.md, md)
    print(md)
    print(f"Dashboard written to {args.html}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
