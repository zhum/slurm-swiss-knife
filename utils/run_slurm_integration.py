#!/usr/bin/env python3
"""Build release-specific images and test disposable Slurm Compose projects."""

import argparse
import json
import os
import re
import shutil
import subprocess
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VERSIONS = ["24.05.5", "26.11.1"]
SLURM_CONF = """ClusterName=integration
SlurmctldHost=slurmctld
SlurmUser=slurm
AuthType=auth/munge
StateSaveLocation=/var/spool/slurmctld
SlurmdSpoolDir=/var/spool/slurmd
SlurmctldPidFile=/run/slurmctld.pid
SlurmdPidFile=/run/slurmd.pid
ProctrackType=proctrack/linuxproc
TaskPlugin=task/none
PlugStackConfig=/etc/slurm/empty_plugstack.conf
SchedulerType=sched/backfill
SelectType=select/cons_tres
SelectTypeParameters=CR_CPU_Memory
ReturnToService=2
SlurmdParameters=config_overrides
AccountingStorageType=accounting_storage/slurmdbd
AccountingStorageHost=slurmdbd
JobAcctGatherType=jobacct_gather/linux
JobAcctGatherFrequency=5
NodeName=c1 CPUs=1 RealMemory=256 State=UNKNOWN
PartitionName=integration Default=YES Nodes=c1 MaxTime=00:10:00 State=UP
"""
SLURMDBD_CONF = """AuthType=auth/munge
DbdHost=slurmdbd
SlurmUser=slurm
StorageType=accounting_storage/mysql
StorageHost=mysql
StorageUser=slurm
StoragePass=integration
StorageLoc=slurm_acct_db
PidFile=/run/slurmdbd/slurmdbd.pid
"""
ENTRYPOINT = """#!/bin/bash
set -euo pipefail
cp /integration-config/slurm.conf /integration-config/slurmdbd.conf /etc/slurm/
touch /etc/slurm/empty_plugstack.conf
chown slurm:slurm /etc/slurm/slurmdbd.conf
chmod 600 /etc/slurm/slurmdbd.conf
mkdir -p /run/munge /run/slurmdbd /var/spool/slurmctld /var/spool/slurmd
chown munge:munge /run/munge
chown slurm:slurm /run/slurmdbd /var/spool/slurmctld
gosu munge /usr/sbin/munged
case "$1" in
    slurmdbd) exec gosu slurm /usr/sbin/slurmdbd -Dvv ;;
    slurmctld) exec gosu slurm /usr/sbin/slurmctld -Dvv ;;
    slurmd) exec /usr/sbin/slurmd -Dvv -N c1 ;;
esac
exit 2
"""


def prepare(version, cluster_repo, directory, run_id):
    """Write a self-contained plan; never edit the sibling cluster repository."""
    if not re.fullmatch(r"\d{2}\.\d{2}\.\d+", version):
        raise ValueError(f"Expected an exact Slurm release, for example 26.11.1: {version}")
    cluster_repo = Path(cluster_repo).resolve()
    if not (cluster_repo / "Dockerfile").is_file():
        raise ValueError(f"No cluster Dockerfile in {cluster_repo}")
    directory = Path(directory).resolve()
    directory.mkdir(parents=True, mode=0o700, exist_ok=False)
    lines = (cluster_repo / "Dockerfile").read_text().splitlines(keepends=True)
    for index, line in enumerate(lines):
        if "git clone https://github.com/SchedMD/slurm.git" in line:
            while index > 0 and lines[index - 1].rstrip().endswith("\\"):
                index -= 1
            lines.insert(index, "RUN yum -y install json-c-devel libyaml-devel && yum clean all\n\n")
            break
    else:
        raise ValueError("Cannot locate the Slurm source build in the cluster Dockerfile")
    base_dockerfile = directory / "Slurm.Dockerfile"
    base_dockerfile.write_text("".join(lines))
    config = directory / "config"
    config.mkdir()
    for name, text in (("slurm.conf", SLURM_CONF), ("slurmdbd.conf", SLURMDBD_CONF), ("entrypoint.sh", ENTRYPOINT)):
        (config / name).write_text(text)
    context = directory / "client"
    context.mkdir()
    for name in ("pyproject.toml", "README.md"):
        shutil.copy2(ROOT / name, context / name)
    shutil.copytree(ROOT / "src", context / "src", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    shutil.copy2(ROOT / "tests/integration/slurm_smoke.py", context / "smoke.py")
    shutil.copy2(ROOT / "utils/collect_slurm_audit.py", context / "collect_slurm_audit.py")
    base_image = f"slurm-docker-cluster:{version}"
    image = f"slurm-cli-integration:{version}-{run_id}"
    (context / "Dockerfile").write_text(
        f"FROM {base_image}\nCOPY . /opt/slurm-cli\n"
        "RUN python3.9 -m pip install --no-cache-dir /opt/slurm-cli\n"
    )
    services = {
        "mysql": {
            "image": "mysql:8.0",
            "platform": "linux/amd64",
            "command": ["--default-authentication-plugin=mysql_native_password"],
            "environment": {"MYSQL_ROOT_PASSWORD": "integration", "MYSQL_DATABASE": "slurm_acct_db", "MYSQL_USER": "slurm", "MYSQL_PASSWORD": "integration"},
            "volumes": ["mysql_data:/var/lib/mysql"],
            "healthcheck": {"test": ["CMD", "mysqladmin", "ping", "-h", "127.0.0.1", "-uroot", "-pintegration"], "interval": "2s", "timeout": "5s", "retries": 90},
        }
    }
    for service, daemon in (("slurmdbd", "slurmdbd"), ("slurmctld", "slurmctld"), ("c1", "slurmd")):
        services[service] = {
            "image": image,
            "platform": "linux/amd64",
            "hostname": service,
            "entrypoint": ["/bin/bash", "/integration-config/entrypoint.sh"],
            "command": [daemon],
            "environment": {"SLURM_TEST_VERSION": version, "SLURM_TEST_RESULTS": "/results"},
            "volumes": ["munge:/etc/munge", f"{config}:/integration-config:ro", f"{directory}:/results"],
        }
    services["slurmdbd"]["depends_on"] = {"mysql": {"condition": "service_healthy"}}
    compose_file = directory / "compose.json"
    compose_file.write_text(json.dumps({"services": services, "volumes": {"munge": {}, "mysql_data": {}}}, indent=2) + "\n")
    project = f"slurm-cli-it-{version.replace('.', '-')}-{run_id}"
    plan = {
        "version": version, "project": project, "directory": str(directory),
        "compose_file": str(compose_file), "image": image, "base_image": base_image,
        "compose": ["docker", "compose", "--project-name", project, "--file", str(compose_file)],
        "build_slurm": ["docker", "build", "--platform", "linux/amd64", "--file", str(base_dockerfile), "--build-arg", f"SLURM_TAG=slurm-{version.replace('.', '-')}-1", "--tag", base_image, str(cluster_repo)],
        "build_client": ["docker", "build", "--platform", "linux/amd64", "--tag", image, str(context)],
    }
    (directory / "plan.json").write_text(json.dumps(plan, indent=2) + "\n")
    return plan


def run(argv, log, timeout=600, check=True):
    with Path(log).open("a") as stream:
        return subprocess.run(argv, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT, check=check, timeout=timeout)


def wait_ready(compose, service, command, timeout, contains=""):
    deadline = time.monotonic() + timeout
    diagnostic = "no response"
    while time.monotonic() < deadline:
        try:
            result = subprocess.run([*compose, "exec", "-T", service, *command], capture_output=True, text=True, timeout=10)
            diagnostic = result.stdout + result.stderr
            if result.returncode == 0 and contains in result.stdout:
                return
        except subprocess.TimeoutExpired:
            diagnostic = "probe timed out"
        time.sleep(1)
    raise TimeoutError(f"{service} not ready after {timeout}s: {diagnostic[-1000:]}")


def run_release(plan, skip_slurm_build, keep, timeout):
    directory = Path(plan["directory"])
    compose = plan["compose"]
    if not skip_slurm_build:
        run(plan["build_slurm"], directory / "build-slurm.log", timeout=3600)
    version = subprocess.run(["docker", "run", "--rm", "--entrypoint", "/usr/bin/scontrol", plan["base_image"], "--version"], check=True, capture_output=True, text=True, timeout=30).stdout.strip()
    (directory / "version.txt").write_text(version + "\n")
    if version != f"slurm {plan['version']}":
        raise ValueError(f"Image version mismatch: expected {plan['version']}, got {version}")
    run(plan["build_client"], directory / "build-client.log", timeout=1200)
    try:
        run([*compose, "up", "-d", "mysql", "slurmdbd"], directory / "startup.log")
        wait_ready(compose, "slurmdbd", ["sacctmgr", "-nP", "show", "cluster"], timeout)
        for args in (["cluster", "name=integration"], ["account", "name=integration"], ["user", "name=root", "account=integration"]):
            run([*compose, "exec", "-T", "slurmdbd", "sacctmgr", "-i", "add", *args], directory / "startup.log")
        run([*compose, "up", "-d", "slurmctld", "c1"], directory / "startup.log")
        wait_ready(compose, "slurmctld", ["scontrol", "ping"], timeout, contains="UP")
        wait_ready(compose, "slurmctld", ["sinfo", "-Nh", "-o", "%N|%t"], timeout, contains="c1|idle")
        run([*compose, "exec", "-T", "slurmctld", "python3.9", "/opt/slurm-cli/smoke.py", "ControllerTests"], directory / "tests.log", timeout=600)
        run([*compose, "exec", "-T", "c1", "python3.9", "/opt/slurm-cli/smoke.py", "LocalTests"], directory / "tests-local.log", timeout=300)
        run([*compose, "exec", "-T", "slurmctld", "python3.9", "/opt/slurm-cli/collect_slurm_audit.py", "--timeout", "5", "--output", "/results/snapshot.json", "--samples-dir", "/results/samples", "--sample-limit", "3"], directory / "collection.log", timeout=300)
    finally:
        try:
            run([*compose, "exec", "-T", "slurmctld", "chown", "-R", f"{os.getuid()}:{os.getgid()}", "/results"], directory / "cleanup.log", check=False)
            run([*compose, "logs", "--no-color"], directory / "compose.log", check=False)
        finally:
            if not keep:
                run([*compose, "down", "--volumes"], directory / "cleanup.log")
                run(["docker", "image", "rm", plan["image"]], directory / "cleanup.log")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--versions", nargs="+", default=DEFAULT_VERSIONS)
    parser.add_argument("--cluster-repo", type=Path, default=ROOT.parent / "slurm-docker-testing-cluster")
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".slurm-integration")
    parser.add_argument("--timeout", type=int, default=180, help="Readiness timeout per service, in seconds")
    parser.add_argument("--skip-slurm-build", action="store_true", help="Reuse existing base images after checking their versions")
    parser.add_argument("--keep", action="store_true", help="Keep this run's disposable containers and volumes for debugging")
    parser.add_argument("--dry-run", action="store_true", help="Write plans/configs without contacting Docker")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    run_id = uuid.uuid4().hex[:10]
    output = args.output_dir.resolve() / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + run_id)
    plans = [prepare(version, args.cluster_repo, output / version, run_id) for version in args.versions]
    if args.dry_run:
        print(json.dumps(plans, indent=2))
        return 0
    results = []
    try:
        for plan in plans:
            print(f"Testing Slurm {plan['version']}; artifacts: {plan['directory']}", flush=True)
            try:
                run_release(plan, args.skip_slurm_build, args.keep, args.timeout)
                results.append({"version": plan["version"], "status": "passed"})
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                results.append({"version": plan["version"], "status": "failed", "error": getattr(exc, "stderr", None) or str(exc)})
            print(json.dumps(results[-1]), flush=True)
    finally:
        (output / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
        print(f"Results: {output / 'summary.json'}", flush=True)
    return int(any(result["status"] != "passed" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
