"""Advertised diagnostic resources must dispatch or explain unsupported operations."""

import json
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import ensure_resource_name, main
from slurm_cli.utils import events, features
from slurm_cli.utils.resources import Resource

QUERIES = [
    ("problems", ["sacctmgr", "--", "list", "problem"]),
    ("prob", ["sacctmgr", "--", "list", "problem"]),
    ("licenses", ["scontrol", "--", "show", "licenses"]),
    ("license", ["scontrol", "--", "show", "licenses"]),
    ("lic", ["scontrol", "--", "show", "licenses"]),
    ("tres", ["sacctmgr", "--", "list", "tres"]),
    ("tr", ["sacctmgr", "--", "list", "tres"]),
    ("resources", ["sacctmgr", "--", "list", "resource"]),
    ("reso", ["sacctmgr", "--", "list", "resource"]),
    ("transactions", ["sacctmgr", "--", "list", "transaction"]),
    ("trans", ["sacctmgr", "--", "list", "transaction"]),
    ("tra", ["sacctmgr", "--", "list", "transaction"]),
]
RUNAWAY = ["runawayjobs", "runaway", "runa", "bad", "bads", "b"]


@pytest.mark.parametrize("command", ["get", "show"])
@pytest.mark.parametrize("resource,argv", QUERIES)
def test_diagnostic_query_routes_to_native_and_preserves_text(command, resource, argv):
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, " native output\n", ""),
    ) as native:
        result = CliRunner().invoke(main, [command, resource])
    assert result.exit_code == 0, result.output
    assert result.output == " native output\n"
    native.assert_called_once_with(argv, capture_output=True, text=True, check=True)


@pytest.mark.parametrize("resource,argv", QUERIES)
def test_diagnostic_query_keeps_all_native_selectors(resource, argv):
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "ok\n", "")
    ) as native:
        result = CliRunner().invoke(
            main, ["get", resource, "Cluster=test", "Where=test"]
        )
    assert result.exit_code == 0, result.output
    assert native.call_args.args[0] == [*argv, "Cluster=test", "Where=test"]


@pytest.mark.parametrize("resource,argv", QUERIES)
def test_diagnostic_permission_failures_are_nonzero(resource, argv):
    error = subprocess.CalledProcessError(1, argv, stderr="RC:2002 Permission denied")
    with patch("subprocess.run", side_effect=error):
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 1
    assert "RC:2002 Permission denied" in result.output


@pytest.mark.parametrize("resource,argv", QUERIES)
def test_diagnostic_unavailable_client_is_reported(resource, argv):
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 1
    assert f"{argv[0]} not found" in result.output


@pytest.mark.parametrize("resource,argv", QUERIES)
def test_diagnostic_dry_run_does_not_run_native_query(resource, argv):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["--dry-run", "get", resource])
    assert result.exit_code == 0, result.output
    assert "DRY RUN: " + " ".join(argv) in result.output
    native.assert_not_called()


@pytest.mark.parametrize("resource", RUNAWAY)
def test_runaway_aliases_decline_repairs(resource):
    with patch.object(Resource, "cached_resource_list", return_value=[]), patch.object(
        Resource, "cached_resource", return_value={}
    ), patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, "No runaway jobs\n", ""),
    ) as native:
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 0, result.output
    assert result.output == "No runaway jobs\n"
    native.assert_called_once_with(
        ["sacctmgr", "--", "show", "runawayjobs"],
        input="n\n",
        capture_output=True,
        text=True,
        check=True,
    )


@pytest.mark.parametrize("resource", RUNAWAY)
def test_runaway_dry_run_never_queries_or_repairs(resource):
    with patch.object(Resource, "cached_resource_list", return_value=[]), patch.object(
        Resource, "cached_resource", return_value={}
    ), patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["--dry-run", "get", resource])
    assert result.exit_code == 0, result.output
    assert "DRY RUN:" in result.output
    native.assert_not_called()


@pytest.mark.parametrize("resource", RUNAWAY)
def test_runaway_permission_errors_are_preserved(resource):
    error = subprocess.CalledProcessError(
        1, "sacctmgr", stderr="RC:2002 Permission denied"
    )
    with patch.object(Resource, "cached_resource_list", return_value=[]), patch.object(
        Resource, "cached_resource", return_value={}
    ), patch("subprocess.run", side_effect=error):
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 1
    assert "RC:2002 Permission denied" in result.output


@pytest.mark.parametrize("resource", ["dumps", "dump"])
def test_dumps_explains_native_export_without_creating_files(resource):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 2
    assert "sacctmgr dump CLUSTER file=PATH" in result.output
    assert "not found" not in result.output
    native.assert_not_called()


@pytest.mark.parametrize(
    "resource", ["problems", "licenses", "tres", "transactions", "events", *RUNAWAY]
)
def test_unsupported_read_only_operations_are_blocked(resource):
    with patch.object(features, "supports", return_value=False), patch(
        "subprocess.run"
    ) as native:
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code != 0
    assert "unsupported" in result.output
    native.assert_not_called()


@pytest.fixture
def event_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(events, "EVENTS_JSON_CACHE_FILE", str(tmp_path / "events.json"))
    monkeypatch.setattr(features, "_identity", lambda: {"cluster": "test"})


@pytest.mark.parametrize("resource", ["events", "event", "ev"])
def test_event_permission_error_is_not_swallowed(event_cache, resource):
    error = subprocess.CalledProcessError(
        1, "sacctmgr", stderr="RC:2002 Permission denied"
    )
    with patch.object(events.Event, "_fetch_events", side_effect=error) as native:
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 1
    assert "RC:2002 Permission denied" in result.output
    native.assert_called_once()


def test_events_preserve_every_filter(event_cache):
    with patch.object(events.Event, "_fetch_events", return_value=[]) as native:
        result = CliRunner().invoke(
            main, ["get", "events", "Nodes=n1", "Start=2026-01-01"]
        )
    assert result.exit_code == 0, result.output
    native.assert_called_once_with({"nodes": "n1", "start": "2026-01-01"})


def test_events_report_missing_client(event_cache):
    with patch.object(events.Event, "_fetch_events", side_effect=FileNotFoundError()):
        result = CliRunner().invoke(main, ["get", "events"])
    assert result.exit_code == 1
    assert "sacctmgr not found" in result.output


@pytest.mark.parametrize(
    ("args", "json_supported", "expected"),
    [
        (
            ["-i", "get", "events"],
            False,
            "Slurm: sacctmgr list event "
            "format=Cluster,ClusterNodes,Duration,Start,End,Event,EventRaw,"
            "NodeName,State,StateRaw,TRES,User,Reason -p",
        ),
        (
            ["--inspect", "show", "event", "Nodes=n1", "States=DRAIN"],
            True,
            "Slurm: sacctmgr list event --json nodes=n1 states=DRAIN",
        ),
        (["get", "ev"], True, "DRY RUN: sacctmgr list event --json"),
    ],
)
def test_events_dry_run_only_previews_query(args, json_supported, expected):
    with patch.object(
        features,
        "supports",
        side_effect=lambda argv: json_supported or "--json" not in argv,
    ), patch("subprocess.run") as native, patch.object(
        Resource, "cache_directory"
    ) as cache:
        result = CliRunner().invoke(main, ["--dry-run", *args])
    assert result.exit_code == 0, result.output
    assert result.output == expected + "\n"
    native.assert_not_called()
    cache.assert_not_called()


@pytest.mark.parametrize("selector", ["partition=gpu", "Nodes=partition=gpu"])
def test_events_dry_run_does_not_resolve_node_selectors(selector):
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(
            main, ["-i", "--dry-run", "get", "events", selector]
        )
    assert result.exit_code == 2, result.output
    assert "use explicit node names" in result.output
    native.assert_not_called()


def test_licenses_has_a_plain_canonical_resource_name():
    assert ensure_resource_name("licenses")[0] == "licenses"


@pytest.mark.parametrize("prefix", [("get",), ("-i", "get"), ("--inspect", "show")])
def test_completed_read_resources_dispatch(
    complete, prefix, event_cache, tmp_path, monkeypatch
):
    # Independent contract: native arguments and a small valid response.
    expected = {
        resource: (argv, "native report\n")
        for resource, argv in QUERIES
        if resource in {"problems", "licenses", "tres", "transactions"}
    }
    expected.update(
        stats=(["sacctmgr", "--", "list", "stats"], "native report\n"),
        resources=(["sacctmgr", "--", "list", "resource"], "native report\n"),
        runawayjobs=(["sacctmgr", "--", "show", "runawayjobs"], "native report\n"),
        drainedtres=(["scontrol", "show", "drainedtres"], "native report\n"),
        topoconf=(["scontrol", "show", "topoconf"], "native report\n"),
        events=(["sacctmgr", "list", "event", "--json"], '{"events": []}'),
        partitions=(
            ["scontrol", "show", "partitions", "--details"],
            (Path(__file__).resolve().parents[1] / "mocks/data/partitions").read_text(),
        ),
        coordinators=(
            ["sacctmgr", "show", "accounts", "withcoord", "--json"],
            '{"accounts": []}',
        ),
    )
    expected["bad"] = expected["runawayjobs"]
    for resource, client, entity in (
        ("nodes", "scontrol", "nodes"),
        ("reservations", "scontrol", "reservations"),
        ("jobs", "scontrol", "job"),
        ("users", "sacctmgr", "users"),
        ("accounts", "sacctmgr", "accounts"),
        ("qos", "sacctmgr", "qos"),
        ("associations", "sacctmgr", "associations"),
    ):
        expected[resource] = (
            [client, "show", entity, "--json"],
            json.dumps({resource: []}),
        )

    monkeypatch.setattr(
        Resource,
        "CACHE_FILES",
        {name: str(tmp_path / f"{name}.json") for name in Resource.CACHE_FILES},
    )
    monkeypatch.setattr(
        Resource,
        "CACHE_LIST_FILES",
        {name: str(tmp_path / f"{name}.list") for name in Resource.CACHE_LIST_FILES},
    )
    monkeypatch.delenv("SLURM_CLI_DRYRUN", raising=False)
    suggestions = complete(*prefix, "")
    assert suggestions == expected.keys()
    for resource in sorted(suggestions):
        argv, payload = expected[resource]
        with patch(
            "subprocess.run",
            return_value=subprocess.CompletedProcess(argv, 0, payload, ""),
        ) as native:
            args = ["--force-update", *prefix, resource]
            result = CliRunner().invoke(main, args)
        assert result.exit_code == 0, (args, result.output)
        # A resource may refresh its cache and then repeat the same query.
        calls = {tuple(call.args[0]) for call in native.call_args_list}
        assert calls == {tuple(argv)}, (args, result.output, calls)
        if payload == "native report\n":
            assert payload in result.stdout, (args, result.stdout)
        if resource in {"bad", "runawayjobs"}:
            assert native.call_args.kwargs["input"] == "n\n"


@pytest.mark.parametrize("resource", ["archive", "archives", "ar", "dump", "dumps"])
def test_exports_are_not_advertised_or_executed(resource, complete):
    assert not complete("get", resource)
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["get", resource])
    assert result.exit_code == 2
    expected = (
        "ArchiveDir" if resource.startswith("ar") else "sacctmgr dump CLUSTER file=PATH"
    )
    assert expected in result.output
    native.assert_not_called()


def test_completed_event_filter_value_reaches_native_query(complete, event_cache):
    assert "events" in complete("-i", "get", "")
    assert "CondFlags=" in complete("-i", "get", "events", "CondF")
    values = complete("-i", "get", "events", "condflags=")
    assert "condflags=Open" in values
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, '{"events":[]}', ""),
    ) as native:
        args = ["-i", "get", "events", "condflags=Open"]
        result = CliRunner().invoke(main, args)
    assert result.exit_code == 0, result.output
    assert native.call_count == 1
    assert native.call_args.args[0] == [
        "sacctmgr",
        "list",
        "event",
        "--json",
        "condflags=Open",
    ]
