"""Run with Python inside the disposable cluster, without pytest's unit mocks."""

import json
import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from slurm_cli.utils import features


def native(*args):
    result = subprocess.run(args, capture_output=True, text=True, timeout=30)
    if result.returncode:
        raise AssertionError(
            f"{args}: exit {result.returncode}\n{result.stdout}\n{result.stderr}"
        )
    return result.stdout


def cli(*args):
    return native(sys.executable, "-m", "slurm_cli.cli", *args)


def wait_for_job(job):
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if "RUNNING" in native("squeue", "-j", job, "-h", "-o", "%T"):
            return
        time.sleep(1)
    raise AssertionError(native("scontrol", "show", "job", job))


class ControllerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        report = json.loads(cli("recheck-features"))
        Path(os.environ["SLURM_TEST_RESULTS"], "features.json").write_text(
            json.dumps(report, indent=2)
        )
        for tool in (
            "scontrol",
            "sacctmgr",
            "squeue",
            "sinfo",
            "scancel",
            "sacct",
            "sbatch",
        ):
            if report["tools"][tool]["status"] != "ok":
                raise AssertionError(
                    f"Capability collection failed: {tool}: {report['tools'][tool]}"
                )

    def test_exact_release(self):
        self.assertEqual(
            native("scontrol", "--version").strip(),
            "slurm " + os.environ["SLURM_TEST_VERSION"],
        )

    def test_accounting_statistics(self):
        self.assertTrue(cli("get", "stats").strip())

    def test_diagnostic_resource_listings(self):
        for resource in (
            "problems",
            "licenses",
            "resources",
            "events",
            "tres",
            "runawayjobs",
            "bad",
            "transactions",
            "jobs",
            "reservations",
            "coordinators",
        ):
            with self.subTest(resource=resource):
                self.assertNotIn("Resource '", cli("get", resource))

    def test_exports_are_not_listings(self):
        for resource, message in (
            ("dumps", "sacctmgr dump CLUSTER file=PATH"),
            ("archives", "ArchiveDir"),
        ):
            with self.subTest(resource=resource):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "slurm_cli.cli",
                        "--inspect",
                        "get",
                        resource,
                    ],
                    capture_output=True,
                    text=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 2)
                self.assertIn(message, result.stderr)
                self.assertNotIn("Slurm:", result.stderr)

    def test_json_views(self):
        for resource in (
            "nodes",
            "partitions",
            "accounts",
            "users",
            "qos",
            "associations",
        ):
            with self.subTest(resource=resource):
                data = json.loads(cli("show", resource, "--json"))
                self.assertTrue(data, resource)

    def test_optional_controller_views(self):
        for command in ("drainedtres", "topoconf"):
            with self.subTest(command=command):
                if features.supports(["scontrol", "show", command]):
                    cli(command)
                    cli("show", command)
                else:
                    result = subprocess.run(
                        [sys.executable, "-m", "slurm_cli.cli", command],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("unsupported", result.stdout + result.stderr)

    def test_partition_writes(self):
        name = "cli_smoke"
        try:
            cli("create", "partitions", name, "nodes=c1", "state=UP")
            cli("update", "partitions", name, "maxtime=00:05:00")
            self.assertIn(
                "MaxTime=00:05:00", native("scontrol", "show", "partition", name)
            )
        finally:
            native("scontrol", "delete", "PartitionName=" + name)

    def test_job_submission_control_and_accounting(self):
        with tempfile.TemporaryDirectory() as directory:
            script = Path(directory) / "smoke.sh"
            script.write_text(
                "#!/bin/sh\n#SBATCH --job-name=cli_smoke\n#SBATCH --account=integration\n#SBATCH --time=00:02:00\nsrun sleep 90\n"
            )
            output = cli("sbatch", str(script))
        match = re.search(r"Submitted batch job (\d+)", output)
        self.assertIsNotNone(match, output)
        job = match[1]
        try:
            wait_for_job(job)
            self.assertIn(
                job,
                json.dumps(
                    json.loads(cli("--force-update", "show", "jobs", job, "--json"))
                ),
            )
        finally:
            cli("delete", "jobs", job, "--yes")
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            report = cli(
                "sacct",
                "--jobs",
                job,
                "--format",
                "JobID,State",
                "--parsable2",
                "--noheader",
            )
            if job in report and "CANCELLED" in report:
                return
            time.sleep(1)
        self.fail(f"Cancelled job missing from accounting: {report}")


class LocalTests(unittest.TestCase):
    def test_local_daemon_commands(self):
        job = (
            native(
                "sbatch",
                "--parsable",
                "--account=integration",
                "--time=00:02:00",
                "--wrap=srun sleep 90",
            )
            .strip()
            .split(";")[0]
        )
        self.assertTrue(job.isdigit(), job)
        self.addCleanup(native, "scancel", job)
        wait_for_job(job)
        for command in ("getent", "listjobs", "liststeps"):
            with self.subTest(command=command):
                if features.supports(["scontrol", command]):
                    cli(command)
                else:
                    result = subprocess.run(
                        [sys.executable, "-m", "slurm_cli.cli", command],
                        capture_output=True,
                        text=True,
                        timeout=30,
                    )
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn("unsupported", result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
