"""Dry-run contracts for the registered CLI commands and resource queries."""

import shlex
import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.resources import Resource

# One valid invocation per registered command. Keep the table independent of
# Click signatures so a new command needs an explicit dry-run contract.
COMMANDS = {
    "_cache-dir": (),
    "assoc_mgr": ("users=alice",),
    "autocomplete": (),
    "batch-script": ("41",),
    "bbstat": (),
    "burstbuffer": (),
    "cancel-reboot": ("n1",),
    "create": ("partitions", "debug"),
    "daemons": (),
    "delete": ("partitions", "debug"),
    "drain": ("n1", "reason=testing"),
    "drainedtres": (),
    "dwstat": (),
    "getent": (),
    "help": ("show",),
    "hold": ("41",),
    "listjobs": (),
    "liststeps": (),
    "load": ("{file}",),
    "ping": (),
    "pstats": (),
    "reboot": ("n1",),
    "recheck-features": (),
    "reconfigure": (),
    "release": ("41",),
    "requeue": ("41",),
    "resources": (),
    "sacct": (),
    "sbatch": ("{file}",),
    "schedloglevel": ("1",),
    "sdf": ("+Backfill",),
    "setdebug": ("info",),
    "setdebugflags": ("+Backfill",),
    "show": ("nodes",),
    "skill": (),
    "suspend": ("41",),
    "swait": ("41",),
    "takeover": (),
    "tasknode": ("41.0", "task=0"),
    "token": (),
    "top": ("41",),
    "topoconf": (),
    "topology": (),
    "undrain": ("n1",),
    "update": ("partitions", "debug", "state=UP"),
    "version": (),
    "write-config": (),
}
LOCAL_COMMANDS = {"_cache-dir", "autocomplete", "help", "resources", "skill"}

READ_QUERIES = {
    "accounts": "sacctmgr show accounts --json",
    "associations": "sacctmgr show associations --json",
    "config": "scontrol show config",
    "coordinators": "sacctmgr show accounts withcoord --json",
    "events": "sacctmgr list event --json",
    "jobs": "scontrol show job --json",
    "nodes": "scontrol show nodes --json",
    "partitions": "scontrol show partitions --details",
    "qos": "sacctmgr show qos --json",
    "reservations": "scontrol show reservations --json",
    "users": "sacctmgr show users --json",
    "bad": "sacctmgr -- show runawayjobs",
    "runawayjobs": "sacctmgr -- show runawayjobs",
    "stats": "sacctmgr -- list stats",
    "problems": "sacctmgr -- list problem",
    "licenses": "scontrol -- show licenses",
    "resources": "sacctmgr -- list resource",
    "transactions": "sacctmgr -- list transaction",
    "tres": "sacctmgr -- list tres",
    "drainedtres": "scontrol show drainedtres",
    "topoconf": "scontrol show topoconf",
}


def test_every_registered_command_has_a_dry_run_case():
    assert COMMANDS.keys() == main.commands.keys()


@pytest.mark.parametrize(("command", "args"), COMMANDS.items())
def test_registered_command_dry_run(command, args, tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path))
    path = tmp_path / "input"
    path.write_text("#!/bin/sh\n")
    with (
        patch("subprocess.run") as native,
        patch("slurm_cli.cli.get_features") as refresh,
    ):
        result = CliRunner().invoke(
            main, ["-i", "--dry-run", command, *(arg.format(file=path) for arg in args)]
        )
    native.assert_not_called()
    refresh.assert_not_called()
    if command == "recheck-features":
        assert result.exit_code == 0, result.output
        assert "Slurm probe: scontrol --help" in result.output
    else:
        assert result.exit_code == 0, result.output or result.exception
        if command not in LOCAL_COMMANDS:
            assert "Slurm: " in result.output or "DRY RUN:" in result.output


@pytest.mark.parametrize(("flags", "label"), [([], "DRY RUN"), (["-i"], "Slurm probe")])
def test_recheck_preview_covers_every_possible_probe_without_running_or_saving(
    flags, label
):
    with (
        patch.object(
            features, "_parse_help", return_value=(["list event"], ["--json"])
        ),
        patch.object(features, "_supports", return_value=True),
        patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess([], 0, "slurm 26.11.1", ""),
        ) as native,
    ):
        features._collect()
        expected = [
            f"{label}{'' if argv[-1] == '--help' else ' (conditional)'}: {shlex.join(argv)}"
            for (argv,), _ in native.call_args_list
        ]

    with (
        patch("subprocess.run") as native,
        patch.object(features, "get_features") as refresh,
        patch.object(features, "write_json_atomic") as save,
    ):
        result = CliRunner().invoke(main, [*flags, "--dry-run", "recheck-features"])
    assert result.exit_code == 0, result.output
    assert result.output.splitlines() == expected
    native.assert_not_called()
    refresh.assert_not_called()
    save.assert_not_called()


@pytest.mark.parametrize(("resource", "query"), READ_QUERIES.items())
def test_read_dry_run_previews_query_without_using_cache(resource, query):
    with (
        patch("subprocess.run") as native,
        patch.object(Resource, "cached_resource") as cache,
    ):
        result = CliRunner().invoke(
            main, ["-i", "--dry-run", "--force-update", "get", resource]
        )
    native.assert_not_called()
    cache.assert_not_called()
    assert result.exit_code == 0, result.output or result.exception
    assert result.output == f"Slurm: {query}\n"


def test_config_preview_uses_text_fallback():
    with (
        patch.object(
            features, "supports", side_effect=lambda argv: "--json" not in argv
        ),
        patch("subprocess.run") as native,
    ):
        result = CliRunner().invoke(main, ["-i", "--dry-run", "--json", "show", "cfg"])
    native.assert_not_called()
    assert result.output == "Slurm: scontrol show config\n"


@pytest.mark.parametrize(
    ("flags", "command"),
    [([], "scontrol show config"), (["--json"], "scontrol show config --json")],
)
def test_config_preview_matches_real_query(flags, command):
    with (
        patch("subprocess.run") as native,
        patch.object(Resource, "cached_resource") as cache,
    ):
        native.return_value.stdout = "{}"
        args = ["-i", *flags, "show", "config"]
        live = CliRunner().invoke(main, args)
        native.assert_called_once()
        native.reset_mock()
        dry_run = CliRunner().invoke(main, ["--dry-run", *args])
    cache.assert_not_called()
    native.assert_not_called()
    assert live.exit_code == dry_run.exit_code == 0
    assert live.stderr == dry_run.output == f"Slurm: {command}\n"


def test_assoc_mgr_dry_run_does_not_resolve_account_members():
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(
            main, ["-i", "--dry-run", "assoc_mgr", "users=account=research"]
        )
    native.assert_not_called()
    assert result.exit_code == 2, result.output


@pytest.mark.parametrize(
    "args", [["nodes", "partition=gpu"], ["jobs", "not:user=alice"], ["n123"]]
)
def test_read_dry_run_requires_selectors_that_need_no_live_lookup(args):
    with patch("subprocess.run") as native, patch.object(
        Resource, "cached_resource"
    ) as cache:
        result = CliRunner().invoke(main, ["-i", "--dry-run", "get", *args])
    native.assert_not_called()
    cache.assert_not_called()
    assert result.exit_code == 2, result.output


@pytest.mark.parametrize(
    ("command", "arguments"),
    [
        (
            "create",
            {
                "accounts": ("research", "description=Research"),
                "associations": ("alice", "account=research"),
                "coordinators": ("alice", "account=research"),
                "nodes": ("n1", "state=future", "cpus=4"),
                "partitions": ("debug", "nodes=n1"),
                "qos": ("normal", "priority=5"),
                "reservations": ("maint", "starttime=now", "duration=60", "nodes=n1"),
                "users": ("alice", "account=research"),
            },
        ),
        (
            "update",
            {
                "accounts": ("research", "description=Research"),
                "associations": ("user=alice", "set", "shares=2"),
                "jobs": ("41", "priority=5"),
                "nodes": ("n1", "state=DRAIN", "reason=testing"),
                "partitions": ("debug", "state=UP"),
                "qos": ("normal", "priority=5"),
                "reservations": ("maint", "duration=60"),
                "tres": ("gres/gpu", "NodeName=n1", "Index=0", "Action=Resume"),
                "users": ("alice", "defaultaccount=research"),
            },
        ),
        (
            "delete",
            {
                "accounts": ("research",),
                "associations": ("user=alice", "account=research"),
                "coordinators": ("user=alice", "account=research"),
                "jobs": ("41",),
                "nodes": ("n1",),
                "partitions": ("debug",),
                "qos": ("normal",),
                "reservations": ("maint",),
                "users": ("alice",),
            },
        ),
    ],
)
def test_advertised_write_resources_dry_run(command, arguments, complete):
    assert complete(command, "") == arguments.keys()
    for resource, args in arguments.items():
        invocation = ["-i", "--dry-run", command, resource, *args]
        with patch("subprocess.run") as native:
            result = CliRunner().invoke(main, invocation)
        native.assert_not_called()
        assert result.exit_code == 0, (invocation, result.output, result.exception)
        assert "DRY RUN:" in result.output or "Slurm: " in result.output, (
            invocation,
            result.output,
        )


def test_partition_stats_preview_lists_all_inputs_in_order():
    with patch.object(Resource, "cached_resource") as cache:
        result = CliRunner().invoke(main, ["-i", "--dry-run", "pstats", "gpu"])
    cache.assert_not_called()
    assert result.output.splitlines() == [
        f"Slurm: {READ_QUERIES[resource]}"
        for resource in ("nodes", "jobs", "partitions")
    ]
