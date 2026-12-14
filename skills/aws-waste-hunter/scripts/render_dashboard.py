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
import base64
import html
import json
import os
import re
import sys
from datetime import datetime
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


ICON = Path(__file__).resolve().parent.parent / "assets" / "helyx-icon.png"


def icon_uri() -> str:
    try:
        return "data:image/png;base64," + base64.b64encode(ICON.read_bytes()).decode("ascii")
    except OSError:
        return "data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=="


def _kpi(value: Any, label: str, bad: bool = False) -> str:
    return f'<div class="card kpi{" bad" if bad else ""}"><b class="num">{e(value)}</b><span>{e(label)}</span></div>'


def headline(data: dict[str, Any], c: dict[str, Any]) -> tuple[str, str]:
    """Return (headline html, lede text). Every figure comes from compute(), never from the model."""
    n, errs, regions = len(c["findings"]), len(data["errors"]), len(data["regions"])
    plural = lambda k, word: f"{k} {word}{'s' if k != 1 else ''}"  # noqa: E731
    if n == 0:
        if errs:
            return ("Scan incomplete", f"{plural(errs, 'check')} could not run, so this is not a clean result.")
        return ("No waste found", f"The checks flagged nothing across {plural(regions, 'region')}. "
                "They cover mechanical waste only, not architecture or commitments.")
    if c["total"] == 0:
        return (f"{plural(n, 'finding')} to review by hand",
                "None of them has a savings estimate, so no dollar figure is claimed.")
    top = next(((k, v) for k, v in c["by_check"].items() if v["known"]), None)
    lede = (f"That is about {money(round(c['total'] * 12, 2))} a year from {plural(n, 'finding')} across "
            f"{plural(regions, 'region')}.")
    if top and len(c["by_check"]) > 1:
        lede += f" The biggest is {top[0]} at {money(top[1]['savings'])} a month."
    lede += " Estimated from list prices, not a quote."
    if errs:
        lede += f" {plural(errs, 'check')} did not run, so this may be understated."
    return (f'You could save <mark class="num">{money(c["total"])}</mark> a month', lede)


def _hero(data: dict[str, Any], c: dict[str, Any]) -> str:
    n, regions = len(c["findings"]), len(data["regions"])
    accounts = data["accounts"]
    account = (f'Account <b class="mono">{e(accounts[0])}</b>' if len(accounts) == 1
               else f"<b>{len(accounts)}</b> accounts")
    head, lede = headline(data, c)
    head = head if "<mark" in head else e(head)
    meta = (f"<li>{account}</li><li><b>{regions}</b> region{'s' if regions != 1 else ''}</li>"
            f"<li><b>{n}</b> finding{'s' if n != 1 else ''}</li>")
    return (f'<p class="eyebrow">AWS waste report</p><h1>{head}</h1><p class="lede">{e(lede)}</p>'
            f'<ul class="meta">{meta}</ul>')


def _checks(c: dict[str, Any]) -> str:
    if not c["by_check"]:
        return ""
    top = max((v["savings"] for v in c["by_check"].values() if v["known"]), default=0.0)
    items = []
    for k, v in c["by_check"].items():
        w = round(v["savings"] / top, 3) if top and v["known"] else 0
        val = money(v["savings"] if v["known"] else None)
        cls = "money num" if v["known"] else "na"
        items.append(
            f'<li class="bar"><span class="label"><code>{e(k)}</code></span>'
            f'<span class="track"><span class="fill" style="--w:{w}"></span></span>'
            f'<span class="val {cls}">{val}<small>{int(v["count"])} finding{"s" if v["count"] != 1 else ""}</small></span></li>')
    return ('<section class="enter d2" aria-labelledby="h-chk"><div class="head"><h2 id="h-chk">Savings by check</h2>'
            f'<p>Per month</p></div><ul class="card bars">{"".join(items)}</ul></section>')


def _rows(data: dict[str, Any], c: dict[str, Any]) -> str:
    if not c["findings"]:
        return ('<div class="empty"><b>No waste found by these checks.</b>'
                "Nothing was flagged. Architecture, commitments and right-sizing are not covered.</div>")
    multi = len(data["accounts"]) > 1
    head = ("<th>Resource</th><th>Check</th><th>Region</th>" + ("<th>Account</th>" if multi else "")
            + '<th>Confidence</th><th class="r">Cost/mo</th><th class="r">Savings/mo</th>')
    body = []
    for f in c["findings"]:
        sav = _num(f.get("estimated_savings_usd"))
        cells = [
            f'<td class="res" data-l="Resource"><code>{e(f["resource_id"])}</code><p>{e(f["reason"])}</p></td>',
            f'<td class="nw" data-l="Check"><code>{e(f["check_id"])}</code></td>',
            f'<td class="nw" data-l="Region">{e(f["region"])}</td>']
        if multi:
            cells.append(f'<td data-l="Account"><code>{e(f.get("account_id"))}</code></td>')
        cells += [
            f'<td data-l="Confidence"><span class="chip {e(f.get("confidence"))}">{e(f.get("confidence"))} confidence</span></td>',
            f'<td class="r num" data-l="Cost/mo">{money(f.get("monthly_cost_usd"))}</td>',
            f'<td class="r num money{"" if sav is not None else " na"}" data-l="Savings/mo">{money(sav)}</td>']
        body.append("<tr>" + "".join(cells) + "</tr>")
    return f'<table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'


def render_html(data: dict[str, Any], c: dict[str, Any], generated: str | None = None,
                theme: str = "auto") -> str:
    template = TEMPLATE.read_text(encoding="utf-8")
    errs = data["errors"]
    kpis = "".join([
        _kpi(len(c["findings"]), "Findings"),
        _kpi(money(c["cost"]), "Monthly cost of flagged resources"),
        _kpi(len(data["regions"]), "Regions scanned"),
        _kpi(len(errs), "Checks that did not run" if errs else "Check errors", bad=bool(errs))])
    items = "".join(
        f'<li><b>Not scanned:</b> <code>{e(x.get("check_id"))}</code> in {e(x.get("region"))} '
        f'(account {e(x.get("account_id"))}). {e(x.get("message"))}</li>' for x in errs)
    errors_block = (f'<div class="card notice err"><h3>{len(errs)} check{"s" if len(errs) != 1 else ""} did not complete</h3>'
                    f"<ul>{items}</ul><p>These areas were NOT fully scanned, so totals may be understated.</p></div>"
                    if errs else "")
    warn = ('<div class="card notice neutral"><h3>Totals differ</h3><p>The scanner reported '
            f'{money(c["reported_total"])} but the findings add up to {money(c["total"])}. '
            "The scanner total differs from the sum of findings; this page shows the sum.</p></div>"
            if c["total_mismatch"] else "")
    note = ('<section aria-labelledby="h-note"><div class="head"><h2 id="h-note">What automation can\'t see</h2></div>'
            '<div class="card notice neutral" style="margin-top:0"><p style="margin-top:0">Commitment strategy '
            "(Savings Plans, Reserved Instances), architecture, data-transfer design and workload right-sizing "
            f'need a human review. <a href="{HELYX_URL}">Talk to Helyx IT</a>.</p></div></section>'
            if c["show_note"] else "")
    pricing = ", ".join(f"{e(r)}: {e(s)}" for r, s in sorted(data["pricing_sources"].items()))
    now = datetime.now()
    repl = {"ICON": icon_uri(), "THEME": f' data-theme="{theme}"' if theme in ("light", "dark") else "", "HERO": _hero(data, c), "KPIS": kpis, "CHECKS": _checks(c),
            "ROWS": _rows(data, c), "ERRORS": errors_block, "WARN": warn, "NOTE": note,
            "PRICING": pricing or "n/a",
            "GENERATED": e(generated or f"{now.day} {now:%b %Y}")}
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
    p.add_argument("--theme", choices=["auto", "light", "dark"], default="auto")
    p.add_argument("--md", type=Path, help="also write the markdown summary to this file")
    args = p.parse_args(argv)
    try:
        data = load_report(args.report)
    except ReportError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    c = compute(data)
    write_private(args.html, render_html(data, c, theme=args.theme))
    md = render_md(data, c)
    if args.md:
        write_private(args.md, md)
    print(md)
    print(f"Dashboard written to {args.html}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
