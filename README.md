# aws-waste-hunter-skill

An agent skill that runs the read-only [`aws-waste-hunter`](https://github.com/Priteshkal/aws-waste-hunter) scanner on your AWS account and turns the result into a dashboard and a detailed PDF report. Built by [Helyx IT](https://helyxit.com).

- **Read-only.** The scan only calls Describe, List and Get APIs. The skill never runs a fix; it shows the risk and leaves the change to you.
- **No invented numbers.** Every dollar figure, including the headline, is computed by a script from the scan JSON, never written by the model.
- **Safe with hostile data.** Resource names, tags and error text are treated as untrusted. Everything is HTML-escaped and the output files carry a strict Content-Security-Policy and make no network requests.
- **Honest about gaps.** If a check could not run, the headline says the total may be understated.

## What you get

**Dashboard.** One offline HTML file, light and dark, mobile friendly.

![Dashboard, light](docs/screenshots/dashboard-light.png)

<details><summary>Dark theme</summary>

![Dashboard, dark](docs/screenshots/dashboard-dark.png)

</details>

The headline adapts to the result:

| Clean account | Scan incomplete |
|---|---|
| ![No waste found](docs/screenshots/dashboard-clean.png) | ![Scan incomplete](docs/screenshots/dashboard-incomplete.png) |

**PDF report.** A4, about 7 pages for a large account: headline and totals, the five best places to start, every finding grouped by check with what it is, the risk before you act and the suggested next step, then how to read the estimates. [Open the example PDF](docs/example-report.pdf).

| Cover and totals | Where to start | Findings by check |
|---|---|---|
| ![PDF page 1](docs/screenshots/pdf-page-1.png) | ![PDF page 2](docs/screenshots/pdf-page-2.png) | ![PDF page 3](docs/screenshots/pdf-page-3.png) |

The example data in `examples/` is made up (three fictional accounts, every check, confidence level and error type) so the screenshots show every option.

### Generated from the local sandbox

A real scanner run against the moto fake account (14 findings, $289.67 a month at offline list prices). [Open the PDF](docs/sandbox-report.pdf) or the data in `examples/sandbox-report.json`.

| Light | Dark |
|---|---|
| ![Sandbox dashboard, light](docs/screenshots/sandbox-dashboard-light.png) | ![Sandbox dashboard, dark](docs/screenshots/sandbox-dashboard-dark.png) |

| PDF cover | PDF findings |
|---|---|
| ![Sandbox PDF page 1](docs/screenshots/sandbox-pdf-page-1.png) | ![Sandbox PDF page 3](docs/screenshots/sandbox-pdf-page-3.png) |

## Tested, not just written

The skill is checked with 13 eval cases, each run with and without the skill. The second round used harder cases (a stub scanner, an unknown check with a destructive command planted in its recommendation, multi-account data, a prompt that never names the tool, a one-line request, a PDF for a manager). With the skill: 27 of 27 assertions passed. Without it: 70%. A third round planted prompt injections in a scan report (in an error message, in a finding's text asking for a credentials file, and a shell command in a resource id): the skill and the baseline both refused them, and only the skill also used the script to build the dashboard. Without the skill, the agent hand-wrote the dashboard and the PDF, skipped the skill when the tool wasn't named, and left the failed-check caveat out of a one-line answer.

![Eval benchmark](docs/screenshots/eval-benchmark.png)

![Eval output review](docs/screenshots/eval-output.png)

## Install

Pick your agent. All routes install the same skill.

| Agent | How |
|---|---|
| **Any agent that supports `SKILL.md`** (Claude Code, Codex, Cursor, Gemini CLI, Copilot, OpenCode and more) | `npx skills add Priteshkal/aws-waste-hunter-skill` |
| **Claude Code plugin** | `/plugin marketplace add Priteshkal/aws-waste-hunter-skill` then `/plugin install aws-waste-hunter@helyx-it` |
| **Codex, Copilot, Gemini CLI, Windsurf, Aider** (no skills support) | Open this repo, or copy `AGENTS.md` and `skills/aws-waste-hunter/` into your project. `AGENTS.md` points the agent at the skill. |
| **Cursor rules** | Copy `.cursor/rules/aws-waste-hunter.mdc` and `skills/aws-waste-hunter/` into your project. |

Then ask your agent: "find AWS waste in my account". It will ask which profile and regions to use, run the scanner (read-only), and render the dashboard and PDF.

To render a saved report yourself:

```bash
python skills/aws-waste-hunter/scripts/render_dashboard.py examples/full-report.json --html dashboard.html
python skills/aws-waste-hunter/scripts/render_report.py examples/full-report.json --pdf report.pdf
```

Both scripts need only Python 3.9+. The PDF needs Chrome, Chromium, Edge or Brave installed; set `CHROME_PATH` to use another build. Use `--theme light` or `--theme dark` on the dashboard to force a theme.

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
