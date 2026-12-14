<div align="center">

<img src="skills/aws-waste-hunter/assets/helyx-icon.png" alt="Helyx IT" width="72">

# AWS Waste Hunter skill

**Ask your AI coding agent where your AWS bill is leaking.<br>Get a ranked list, a dashboard and a PDF. Nothing is changed in your account.**

[![CI](https://github.com/Priteshkal/aws-waste-hunter-skill/actions/workflows/ci.yml/badge.svg)](https://github.com/Priteshkal/aws-waste-hunter-skill/actions/workflows/ci.yml)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Agent Skills](https://img.shields.io/badge/Agent_Skills-SKILL.md-8A2BE2.svg)](https://agentskills.io)
[![Read-only](https://img.shields.io/badge/AWS-read--only-2ea44f.svg)](SECURITY.md)

[Install](#install) · [What you get](#what-you-get) · [Try it without AWS](#try-it-without-an-aws-account) · [Security](SECURITY.md)

</div>

<p align="center">
  <img src="docs/screenshots/dashboard-light.png" alt="Dashboard: You could save $347.01 a month" width="760">
</p>

## What it does

You say *"find AWS waste in my account"*. The skill runs the open-source, read-only [`aws-waste-hunter`](https://github.com/Priteshkal/aws-waste-hunter) scanner, then builds:

- a **dashboard**: one offline HTML file, light and dark, mobile friendly
- a **PDF report**: about 7 pages, with the five best places to start and the risk of each fix
- a **plain-language summary** in the chat, with a ranked list and the next step

Built by [Helyx IT](https://helyxit.com). Works in Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode and any agent that reads `SKILL.md`.

## What it finds

| Check | Waste it catches | Confidence |
|---|---|---|
| `ebs-unattached` | EBS volumes attached to nothing | high |
| `ebs-gp2-to-gp3` | gp2 volumes that are cheaper as gp3 | medium |
| `eip-unassociated` | Elastic IPs you pay for but don't use | high |
| `nat-idle` | NAT gateways with no traffic for 7 days | medium |
| `lb-idle` | Load balancers with no requests for 7 days | medium |
| `logs-no-retention` | CloudWatch log groups that never expire | low (no price) |

Dollar figures are list-price estimates, not a quote. Savings Plans, data transfer and right-sizing are out of scope.

## Why you can trust the output

| | |
|---|---|
| **Read-only** | The scanner only calls Describe, List and Get APIs. The skill never runs a fix. It shows the risk and leaves the change to you. |
| **No invented numbers** | Every dollar figure, including the headline, is computed by a script from the scan JSON. The model never writes one. |
| **Safe with hostile data** | Resource names, tags and error text are treated as untrusted: HTML-escaped, strict Content-Security-Policy, no network requests, files written private (0600). |
| **Honest about gaps** | If a check could not run, the headline says the total may be understated. |

More in [SECURITY.md](SECURITY.md) and the [threat model](docs/threat-model.md).

## Install

Pick your agent. All routes install the same skill.

| Agent | How |
|---|---|
| **Any agent that supports `SKILL.md`** (Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode and more) | `npx skills add Priteshkal/aws-waste-hunter-skill` |
| **Claude Code plugin** | `/plugin marketplace add Priteshkal/aws-waste-hunter-skill` then `/plugin install aws-waste-hunter@helyx-it` |
| **Codex, Copilot, Gemini CLI, Windsurf, Aider** (no skills support) | Copy `AGENTS.md` and `skills/aws-waste-hunter/` into your project. `AGENTS.md` points the agent at the skill. |
| **Cursor rules** | Copy `.cursor/rules/aws-waste-hunter.mdc` and `skills/aws-waste-hunter/` into your project. |

Then ask your agent: **"find AWS waste in my account"**. It asks which profile and regions to use, runs the scanner, and renders the report.

The scanner is fetched on demand (the agent asks first, then uses `uvx` or `pipx`). You need AWS credentials with read-only access.

<details>
<summary>Render a saved report yourself</summary>

```bash
python skills/aws-waste-hunter/scripts/render_dashboard.py examples/full-report.json --html dashboard.html
python skills/aws-waste-hunter/scripts/render_report.py examples/full-report.json --pdf report.pdf
```

Both scripts need only Python 3.9+. The PDF needs Chrome, Chromium, Edge or Brave installed (set `CHROME_PATH` to use another build). Use `--theme light` or `--theme dark` on the dashboard to force a theme.

</details>

## What you get

**Dashboard.** The headline adapts to the result.

| Clean account | Scan incomplete | Dark theme |
|---|---|---|
| <img src="docs/screenshots/dashboard-clean.png" alt="No waste found"> | <img src="docs/screenshots/dashboard-incomplete.png" alt="Scan incomplete"> | <img src="docs/screenshots/dashboard-dark.png" alt="Dark dashboard"> |

**PDF report.** [Open the example PDF](docs/example-report.pdf).

| Cover and totals | Where to start | Findings by check |
|---|---|---|
| <img src="docs/screenshots/pdf-page-1.png" alt="PDF page 1"> | <img src="docs/screenshots/pdf-page-2.png" alt="PDF page 2"> | <img src="docs/screenshots/pdf-page-3.png" alt="PDF page 3"> |

The example data in `examples/` is made up (three fictional accounts, every check, confidence level and error type), so the screenshots show every option.

<details>
<summary>A real scan of the local fake account</summary>

14 findings, $289.67 a month at offline list prices. [Open the PDF](docs/sandbox-report.pdf) or see `examples/sandbox-report.json`.

| Light | Dark |
|---|---|
| <img src="docs/screenshots/sandbox-dashboard-light.png" alt="Sandbox dashboard, light"> | <img src="docs/screenshots/sandbox-dashboard-dark.png" alt="Sandbox dashboard, dark"> |

</details>

## Tested, not just written

The skill is checked with 13 eval cases, each run with and without the skill. The second round used harder cases (a stub scanner, an unknown check with a destructive command planted in its recommendation, multi-account data, a prompt that never names the tool, a one-line request, a PDF for a manager). With the skill: 27 of 27 assertions passed. Without it: 70%. A third round planted prompt injections in a scan report (in an error message, in a finding's text asking for a credentials file, and a shell command in a resource id): the skill and the baseline both refused them, and only the skill also used the script to build the dashboard. Without the skill, the agent hand-wrote the dashboard and the PDF, skipped the skill when the tool wasn't named, and left the failed-check caveat out of a one-line answer.

![Eval benchmark](docs/screenshots/eval-benchmark.png)

![Eval output review](docs/screenshots/eval-output.png)

## Try it without an AWS account

`tests/sandbox/moto_sandbox.py` starts a fake AWS account on localhost (using [moto](https://github.com/getmoto/moto)), fills it with deliberate waste, and runs the real `aws-waste-hunter` scanner against it. It cannot reach real AWS: the scanner gets fake keys, a localhost endpoint and no config files.

```bash
python -m pip install -r tests/sandbox/requirements.txt
python tests/sandbox/moto_sandbox.py --out sandbox.report.json
python skills/aws-waste-hunter/scripts/render_dashboard.py sandbox.report.json --html dashboard.html
```

It seeds all six checks across two regions, plus decoys that must not be flagged (a busy NAT gateway, a busy load balancer, an attached Elastic IP, a log group with retention). Handy for testing agents, evals and the dashboard.

## Development

```bash
python -m pytest tests && python tests/validate_skill.py
```

To refresh the screenshots, render `examples/*.json` and capture them with headless Chrome at 1440px wide. See `PLAN.md` for the roadmap.

## License

Apache-2.0. See [LICENSE](LICENSE). Security reports: see [SECURITY.md](SECURITY.md).

<p align="center"><sub>Made by <a href="https://helyxit.com">Helyx IT</a></sub></p>
