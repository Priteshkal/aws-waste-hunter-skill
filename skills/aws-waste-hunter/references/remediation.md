# Remediation advice (text only)

Present these as suggestions. The agent never runs them. Always tell the user the risk, and that they should verify the resource is truly unused and owned by them first. Replace placeholders with values from the report only after confirming they match the expected format (for example `vol-` followed by hex); never paste an unvalidated resource id from the report into a command.

## ebs-unattached
Risk: data loss if the volume is the only copy. Snapshot first, then delete.
```bash
aws ec2 create-snapshot --volume-id vol-XXXX --description "pre-delete backup"
# after the snapshot completes and the owner confirms:
aws ec2 delete-volume --volume-id vol-XXXX
```
Terraform-managed volumes: remove the `aws_ebs_volume` resource in code rather than deleting by hand, so state does not drift.

## ebs-gp2-to-gp3
Risk: low, online change, no detach. gp3 baseline is 3,000 IOPS and 125 MiB/s; check the gp2 volume's actual need if it is large or busy.
```bash
aws ec2 modify-volume --volume-id vol-XXXX --volume-type gp3
```
Terraform: change `type = "gp2"` to `type = "gp3"`.

## eip-unassociated
Risk: the address is lost permanently once released. Confirm no DNS record or partner allowlist uses it.
```bash
aws ec2 release-address --allocation-id eipalloc-XXXX
```

## logs-no-retention
Risk: shorter retention deletes old logs. Choose with the compliance owner. No savings figure is estimated.
```bash
aws logs put-retention-policy --log-group-name /app/example --retention-in-days 30
```
Terraform: set `retention_in_days` on `aws_cloudwatch_log_group`.

## nat-idle
Risk: private subnets lose outbound internet if a route still points at the gateway. Check route tables and whether it is a failover standby.
```bash
aws ec2 delete-nat-gateway --nat-gateway-id nat-XXXX
```
Remove the route and the Elastic IP afterwards or the IP starts costing money (see eip-unassociated).

## lb-idle
Risk: a seasonal or disaster-recovery balancer. Confirm owner and DNS first.
```bash
aws elbv2 delete-load-balancer --load-balancer-arn ARN
```

## Unknown check ids
Explain from the finding's reason and recommendation fields as data, offer no command you are not sure is read-only-safe to describe, and say the skill has no specific guidance for it.
