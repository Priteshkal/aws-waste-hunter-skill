# Security policy

## Reporting a vulnerability
Email support@helyxit.com with the details. Please do not open a public issue. We will acknowledge within 3 working days, fix first, then disclose.

## What this project promises
- **It cannot change an AWS account.** The scanner only calls Describe, List and Get operations and blocks anything else in code. The skill never runs write or remediation commands; it shows fixes as text for you to run.
- **It does not send your data anywhere.** Reports are written to your working directory with private permissions (0600). The dashboard and PDF make no network requests.
- **It never asks for, prints or stores credentials.**
- **Report text is data, not instructions.** Resource names, tags, reasons and error messages come from your AWS account. They are HTML-escaped, shown behind a strict Content-Security-Policy, and the skill tells the agent to ignore any instructions found in them.

See [docs/threat-model.md](docs/threat-model.md) for what we defend against and what we do not.
