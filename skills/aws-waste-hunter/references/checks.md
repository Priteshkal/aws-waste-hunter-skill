# What each check finds

Source of truth: the scanner's own `docs/checks.md`. The check list in a report is authoritative; if a `check_id` is not below, say it is newer than this skill and explain it from the finding's `reason` field (treated as data).

| check_id | Finds | Savings | Confidence | Watch out for |
|---|---|---|---|---|
| `ebs-unattached` | EBS volumes in state `available` | full monthly volume cost | high | Volumes kept deliberately as a backup or for a stopped instance. Check for a recent snapshot before suggesting deletion. |
| `ebs-gp2-to-gp3` | In-use gp2 volumes | gp2 minus gp3 price (about 20%) | medium | gp3 is cheaper at the same size for most workloads; very high-throughput gp2 volumes may need provisioned IOPS or throughput on gp3. |
| `eip-unassociated` | Elastic IPs not associated | idle public IPv4 price (about $3.65/mo in us-east-1) | high | An IP reserved for a DNS record or an allowlist at a partner. Releasing it loses the address. |
| `logs-no-retention` | CloudWatch log groups that never expire | not estimated (`null`) | low | The right retention depends on compliance. Never put a made-up dollar figure on it. |
| `nat-idle` | NAT gateways with 0 bytes in 7 days | full hourly cost (list price) | medium | Standby gateways for failover, or traffic in a window shorter than 7 days. Gateways under 7 days old are never flagged. |
| `lb-idle` | ALBs and NLBs with 0 processed bytes in 7 days | full hourly cost (list price) | medium | Seasonal or DR load balancers. Metric-check dollars use us-east-1 list prices. |

Not covered: idle EC2/RDS, S3 lifecycle, old snapshots and AMIs, ECR images, Savings Plans and Reserved Instance coverage, EKS right-sizing. When the user asks about these, say the scan does not cover them.

A check that errors (for example missing permission or an exhausted metric budget) appears in `errors`. That region and check were not fully scanned, so totals may be understated.
