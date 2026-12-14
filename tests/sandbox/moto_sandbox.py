#!/usr/bin/env python3
"""A fake AWS account with deliberate waste, served locally by moto, scanned with the real scanner.

Nothing here can reach a real AWS account: the scanner subprocess gets a hand-built environment
(fake keys, endpoint pointing at localhost, no config or credentials files, no profile).

Usage:
    python tests/sandbox/moto_sandbox.py --out report.json [--keep-running]

Needs: pip install aws-waste-hunter "moto[server]" boto3 freezegun
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
from freezegun import freeze_time
from moto.server import ThreadedMotoServer

REGIONS = ["us-east-1", "eu-west-1"]
PORT = 5123

# Expected result of the seeded account, used by the test. Prices are the scanner's offline list
# prices, so these figures only change if the scanner's price table changes.
EXPECTED = {
    "ebs-unattached": 3,   # 1000 GiB gp3 + 500 GiB gp3 (us-east-1), 200 GiB gp2 (eu-west-1)
    "ebs-gp2-to-gp3": 2,   # 2000 GiB gp2 attached to an instance, plus that instance's 8 GiB root volume
    "eip-unassociated": 3, # 2 in us-east-1, 1 in eu-west-1; one associated EIP must NOT appear
    "nat-idle": 2,         # one per region; a busy gateway must NOT appear
    "lb-idle": 2,          # an idle ALB and an idle NLB; a busy ALB must NOT appear
    "logs-no-retention": 2,
}


def _client(service: str, region: str, endpoint: str):
    return boto3.client(service, region_name=region, endpoint_url=endpoint,
                        aws_access_key_id="testing", aws_secret_access_key="testing")


def _network(ec2):
    vpc = ec2.create_vpc(CidrBlock="10.0.0.0/16")["Vpc"]["VpcId"]
    subnet = ec2.create_subnet(VpcId=vpc, CidrBlock="10.0.1.0/24")["Subnet"]["SubnetId"]
    return vpc, subnet


def _nat(ec2, subnet):
    alloc = ec2.allocate_address(Domain="vpc")["AllocationId"]
    return ec2.create_nat_gateway(SubnetId=subnet, AllocationId=alloc)["NatGateway"]["NatGatewayId"]


def seed(endpoint: str) -> None:
    """Create the waste. Resources a check only judges after 7 days are created 10 days in the past."""
    past = datetime.now(timezone.utc) - timedelta(days=10)
    with freeze_time(past):
        for region in REGIONS:
            ec2 = _client("ec2", region, endpoint)
            vpc, subnet = _network(ec2)
            az = f"{region}a"
            if region == "us-east-1":
                for size in (1000, 500):
                    ec2.create_volume(AvailabilityZone=az, Size=size, VolumeType="gp3")
                inst = ec2.run_instances(ImageId="ami-12c6146b", MinCount=1, MaxCount=1,
                                         SubnetId=subnet)["Instances"][0]["InstanceId"]
                big = ec2.create_volume(AvailabilityZone=az, Size=2000, VolumeType="gp2")["VolumeId"]
                ec2.attach_volume(VolumeId=big, InstanceId=inst, Device="/dev/sdf")
                for _ in range(2):
                    ec2.allocate_address(Domain="vpc")
                kept = ec2.allocate_address(Domain="vpc")["AllocationId"]
                ec2.associate_address(AllocationId=kept, InstanceId=inst)
                _nat(ec2, subnet)  # idle
                busy = _nat(ec2, subnet)
                elb = _client("elbv2", region, endpoint)
                subnets = [subnet, ec2.create_subnet(VpcId=vpc, CidrBlock="10.0.2.0/24",
                                                     AvailabilityZone="us-east-1b")["Subnet"]["SubnetId"]]
                elb.create_load_balancer(Name="staging-api-alb", Subnets=subnets, Type="application")
                elb.create_load_balancer(Name="batch-ingest-nlb", Subnets=subnets, Type="network")
                busy_lb = elb.create_load_balancer(Name="prod-web-alb", Subnets=subnets,
                                                   Type="application")["LoadBalancers"][0]
                logs = _client("logs", region, endpoint)
                logs.create_log_group(logGroupName="/app/payments/prod")
                logs.create_log_group(logGroupName="/ecs/worker")
                logs.create_log_group(logGroupName="/aws/lambda/healthy")
                logs.put_retention_policy(logGroupName="/aws/lambda/healthy", retentionInDays=30)
            else:
                ec2.create_volume(AvailabilityZone=az, Size=200, VolumeType="gp2")
                ec2.allocate_address(Domain="vpc")
                _nat(ec2, subnet)  # idle
    # Traffic for the resources that must NOT be flagged, written at the real current time.
    now = datetime.now(timezone.utc)
    cw = _client("cloudwatch", "us-east-1", endpoint)
    cw.put_metric_data(Namespace="AWS/NATGateway", MetricData=[{
        "MetricName": "BytesOutToDestination", "Dimensions": [{"Name": "NatGatewayId", "Value": busy}],
        "Timestamp": now - timedelta(days=1), "Value": 5e9, "Unit": "Bytes"}])
    dim = busy_lb["LoadBalancerArn"].split(":loadbalancer/", 1)[1]
    cw.put_metric_data(Namespace="AWS/ApplicationELB", MetricData=[{
        "MetricName": "ProcessedBytes", "Dimensions": [{"Name": "LoadBalancer", "Value": dim}],
        "Timestamp": now - timedelta(days=1), "Value": 2e9, "Unit": "Bytes"}])


def scan_env(endpoint: str, home: Path) -> dict[str, str]:
    """A from-scratch environment, never a copy of the caller's, so no real credentials can leak in."""
    return {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(home),
        "AWS_ENDPOINT_URL": endpoint,
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_DEFAULT_REGION": "us-east-1",
        "AWS_CONFIG_FILE": os.devnull,
        "AWS_SHARED_CREDENTIALS_FILE": os.devnull,
        "AWS_EC2_METADATA_DISABLED": "true",
    }


def run_scan(endpoint: str, out: Path) -> int:
    exe = Path(sys.executable).parent / "aws-waste-hunter"
    cmd = [str(exe) if exe.exists() else "aws-waste-hunter", "scan", "--regions", ",".join(REGIONS),
           "--pricing", "offline", "--format", "json", "--output", str(out)]
    with tempfile.TemporaryDirectory() as home:
        return subprocess.run(cmd, env=scan_env(endpoint, Path(home)), timeout=300).returncode


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--out", type=Path, default=Path("sandbox.report.json"))
    p.add_argument("--keep-running", action="store_true", help="leave the fake AWS up for manual poking")
    args = p.parse_args(argv)
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=PORT, verbose=False)
    server.start()
    endpoint = f"http://127.0.0.1:{PORT}"
    try:
        seed(endpoint)
        code = run_scan(endpoint, args.out)
        print(f"scanner exit code {code}; report at {args.out}")
        if args.keep_running:
            input(f"fake AWS at {endpoint}; press Enter to stop")
        return 0 if args.out.exists() else 1
    finally:
        server.stop()


if __name__ == "__main__":
    sys.exit(main())
