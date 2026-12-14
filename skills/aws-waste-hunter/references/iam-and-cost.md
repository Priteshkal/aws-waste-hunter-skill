# IAM, install fallbacks and scan cost

## Least-privilege access
The scanner needs 20 read-only actions, no wildcards, listed in `iam/policy.json` in the aws-waste-hunter repo (https://github.com/Priteshkal/aws-waste-hunter). Recommend an SSO or dedicated read-only profile. Do not use admin credentials for a scan if a read-only option exists.

Other accounts: the scanner assumes a read-only role with `--role-arn` and an ExternalId (`--external-id`); the Terraform module is `terraform/scanner-role` in the same repo. Pass the ExternalId through an environment variable, never inline in shared logs.

## Installing the scanner (ask first)
1. `uvx aws-waste-hunter scan ...` runs it without a global install.
2. `pipx install aws-waste-hunter`.
3. Docker, with AWS config mounted read-only:
   `docker run --rm -v ~/.aws:/home/scanner/.aws:ro aws-waste-hunter scan --region us-east-1 --profile NAME`
   (build the image from the repo's Dockerfile first).
Tell the user which one you propose and why; do not install silently. Minimum version is in this skill's frontmatter (`min-scanner-version`).

## What a scan costs the user
Only CloudWatch `GetMetricData`, about $0.01 per 1,000 metrics requested. The scanner charges every query against `--max-metrics` (default 200 per account and region, about $0.002) before making it. `--all-regions` multiplies by the number of enabled regions and accounts, still cents. Say this before an all-regions scan. The Price List API is free. `--pricing offline` avoids Price List calls; `--max-metrics 0` disables metric checks (nat-idle and lb-idle will not run).
