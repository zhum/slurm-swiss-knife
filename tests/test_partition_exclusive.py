"""Partition exclusivity modes and legacy compatibility."""

import json
import subprocess
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.partitions import Partition
from slurm_cli.utils.profiles import RESOURCE_FIELDS


@pytest.fixture(autouse=True)
def exclusive_client(monkeypatch):
    monkeypatch.setattr(
        features,
        "get_features",
        lambda: {"tools": {"scontrol": {"version": "26.11.1"}}},
    )


@pytest.mark.parametrize("mode", ["no", "none", "node", "user", "topo"])
@pytest.mark.parametrize("action", ["create", "update"])
def test_exclusive_arguments(mode, action):
    with patch("slurm_cli.utils.partitions.run_slurm") as run:
        getattr(Partition, action)("gpu", exclusive=mode.upper())
    run.assert_called_once()
    assert f"exclusive={mode.upper()}" in " ".join(run.call_args.args[0])


@pytest.mark.parametrize("kwargs", [{"exclusive": "yes"}, {"excl": "user"}])
def test_invalid_or_ambiguous_exclusive(kwargs):
    with (
        patch("slurm_cli.utils.partitions.run_slurm") as run,
        pytest.raises(click.BadParameter),
    ):
        Partition.update("gpu", **kwargs)
    run.assert_not_called()


def test_legacy_exclusiveuser():
    values = {}
    assert Partition._check_args({"exclusiveuser": "YES"}, values, {}, {})
    assert values == {"exclusiveuser": "YES"}


def test_exclusive_cli_dry_run():
    result = CliRunner().invoke(
        main, ["update", "partitions", "gpu", "exclusive=topo", "--dry-run"]
    )
    assert result.exit_code == 0, result.output
    assert "scontrol update partitionname=gpu exclusive=topo" in result.output


def test_exclusive_raw_json(capsys):
    data = {"gpu": {"Exclusive": "USER", "ExclusiveUser": "YES"}}
    Partition.show(data=data, style="json")
    assert json.loads(capsys.readouterr().out) == data


@pytest.mark.parametrize("mode", [None, "NO", "NODE", "USER", "TOPO"])
def test_exclusive_display(mode, capsys):
    data = dict(
        State="UP",
        TotalNodes=1,
        TotalCPUs=4,
        MaxTime="UNLIMITED",
        DefaultTime="NONE",
        Nodes="n1",
        ExclusiveUser="NO",
        ExclusiveTopo="NO",
    )
    if mode is not None:
        data["Exclusive"] = mode
    Partition.show(data={"gpu": data.copy()})
    output = capsys.readouterr().out
    assert "Unknown partition fields" not in output
    assert ("exclusive:" in output) == (mode not in (None, "NO"))
    if mode not in (None, "NO"):
        assert mode in output
    Partition.show(
        data={"gpu": data.copy()},
        profile_str="partitions.template=mode={Exclusive}",
    )
    assert capsys.readouterr().out.strip() == f"mode={mode or '-'}"
    Partition.show(
        data={"gpu": data.copy()},
        style="csv",
        profile_str="partitions.columns=Exclusive",
    )
    assert capsys.readouterr().out.splitlines()[1] == (mode or "")


def test_exclusive_discovery_and_completion():
    assert "Exclusive" in Partition.get_profile_fields()
    assert "exclusive" in RESOURCE_FIELDS["partitions"]
    result = CliRunner().invoke(main, ["autocomplete"])
    assert result.exit_code == 0, result.output
    partition_fields = next(
        line for line in result.output.splitlines() if 'partitions) fields="' in line
    )
    assert " exclusive " in partition_fields
    script = Partition.generate_autocomplete_options()
    completed = subprocess.run(
        [
            "bash",
            "-c",
            script
            + """
_slurm_cache_partitions() { :; }
_slurm_parse_keyval() { _key=exclusive; _val=; }
_slurm_complete_value() { printf '%s' "$1"; }
COMP_WORDS=(slurm-cli update partitions gpu exclusive=)
COMP_CWORD=4
_slurm_cli_partitions_autocomplete update 4
""",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(completed.stdout.lower().split()) == {
        "no",
        "none",
        "node",
        "user",
        "topo",
    }
