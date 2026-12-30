"""Trace native Slurm calls without changing command output."""

import inspect
import json
import shlex
import subprocess
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.resources import Resource


@pytest.mark.parametrize("flag", ["--inspect", "-i"])
def test_inspect_jobs_traces_before_execution_and_keeps_cache(tmp_path, flag):
    fields = inspect.signature(CliRunner).parameters
    runner = CliRunner(**({"mix_stderr": False} if "mix_stderr" in fields else {}))
    cache_files = {"jobs": str(tmp_path / "jobs.json")}
    list_files = {"jobs": str(tmp_path / "jobs.list")}
    argv = ["scontrol", "show", "job", "--json"]
    args = ["--json", "get", "jobs"]

    def fetch(command, **kwargs):
        assert command == argv
        echo.assert_any_call("Slurm: scontrol show job --json", err=True)
        return subprocess.CompletedProcess(command, 0, '{"jobs": [{"job_id": 42}]}', "")

    with (
        patch.object(features, "_identity", return_value={}),
        patch.object(Resource, "CACHE_FILES", cache_files),
        patch.object(Resource, "CACHE_LIST_FILES", list_files),
        patch.object(click, "echo", wraps=click.echo) as echo,
        patch("subprocess.run", side_effect=fetch) as native,
    ):
        traced = runner.invoke(main, [flag, *args])
        assert traced.exit_code == 0, traced.exception
        assert traced.stderr == "Slurm: scontrol show job --json\n"
        assert json.loads(traced.stdout)[0]["job_id"] == "42"
        for flags in (["--inspect"], []):
            cached = runner.invoke(main, [*flags, *args])
            assert cached.exit_code == 0
            assert cached.stdout == traced.stdout
            assert cached.stderr == ""
        native.assert_called_once()


def test_inspect_quotes_arguments_and_labels_capability_probes():
    fields = inspect.signature(CliRunner).parameters
    runner = CliRunner(**({"mix_stderr": False} if "mix_stderr" in fields else {}))
    argv = ["squeue", "-o", "%i %j"]

    def collect(*, refresh):
        features._probe(argv)
        return {}

    with (
        patch("slurm_cli.cli.get_features", side_effect=collect),
        patch(
            "subprocess.run", return_value=subprocess.CompletedProcess(argv, 0, "", "")
        ),
    ):
        result = runner.invoke(main, ["--inspect", "recheck-features"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout) == {}
    assert shlex.split(result.stderr.removeprefix("Slurm probe: ")) == argv
