"""JSON metadata setters, native writes, profiles, and accounting retrieval."""

import json
import subprocess
from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.jobs import Job
from slurm_cli.utils.nodes import Node
from slurm_cli.utils.partitions import Partition
from slurm_cli.utils.profiles import RESOURCE_FIELDS, format_with_template
from slurm_cli.utils.reservations import Reservation
from slurm_cli.utils.resources import Resource
from slurm_cli.utils.write_options import validate


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    report = {
        "tools": {
            "scontrol": {
                "status": "ok",
                "version": "26.11.1",
                "commands": [
                    "update",
                    "create",
                    "show job",
                    "show node",
                    "show partition",
                    "show reservation",
                ],
                "options": ["--json", "--details"],
                "json": {},
                "checks": {},
            },
            "sacct": {
                "status": "ok",
                "options": ["--jobs", "--kv"],
                "commands": [],
                "json": {},
                "checks": {},
            },
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    monkeypatch.setattr(
        features, "supports", lambda argv: features._supports(report, argv)
    )
    return report


@pytest.mark.parametrize(
    "resource,selector",
    [
        ("jobs", "jobid=42"),
        ("nodes", "NodeName=42"),
        ("partitions", "partitionname=42"),
        ("reservations", "reservationname=42"),
    ],
)
@pytest.mark.parametrize(
    "assignment",
    [
        'KV={"project":"A B", "label":"x=y", "nested":{"set":false}}',
        'kv={"quote":"O\'Brien", "list":[1,true,null]}',
        "KV=",
        'KVPatch=[{"op":"add","path":"/project","value":"A B"}]',
    ],
)
def test_metadata_native_update(resource, selector, assignment):
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as run:
        result = CliRunner().invoke(main, ["update", resource, "42", assignment])
    assert result.exit_code == 0, result.output
    argv = run.call_args.args[0]
    assert argv[:3] == ["scontrol", "update", selector]
    assert argv[3].split("=", 1)[0].lower() == assignment.split("=", 1)[0].lower()
    assert argv[3].split("=", 1)[1] == assignment.split("=", 1)[1]
    run.assert_called_once()


@pytest.mark.parametrize(
    "assignment",
    [
        "KV=[]",
        "KV=null",
        "KV=1",
        "KV=no",
        'KV={"x":NaN}',
        'KV={"x":1e999}',
        "KV+= {}",
        "KVPatch={}",
        "KVPatch=[{}]",
        'KVPatch=[{"op":"bad","path":"/x"}]',
        'KVPatch=[{"op":"add","path":"/x"}]',
        'KVPatch=[{"op":"remove","path":"x"}]',
        'KVPatch=[{"op":"remove","path":"/bad~2"}]',
        'KVPatch=[{"op":"copy","path":"/x"}]',
    ],
)
def test_invalid_json_or_patch_never_launches(assignment):
    with pytest.raises(click.BadParameter):
        validate("scontrol", [assignment])
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["update", "nodes", "n1", assignment, "--dry-run"]
        )
    assert result.exit_code != 0
    run.assert_not_called()


@pytest.mark.parametrize(
    "operation",
    [
        {"op": "add", "path": "/x", "value": None},
        {"op": "replace", "path": "/x", "value": False},
        {"op": "test", "path": "/x", "value": 1},
        {"op": "remove", "path": "/a~1b~0"},
        {"op": "copy", "path": "/x", "from": ""},
        {"op": "move", "path": "/x", "from": "/y"},
    ],
)
def test_patch_operations_are_validated_without_local_application(operation):
    assert validate("scontrol", ["KVPatch=" + json.dumps([operation])]) == {"kvpatch"}


@pytest.mark.parametrize(
    "options",
    [
        ["KV={}", "KVPatch=[]"],
        ["KV={}", "kv={}"],
        ["create", "KVPatch=[]"],
        ["KV=" + json.dumps({"x": "a" * (1024 * 1024)})],
    ],
)
def test_conflicts_create_patch_duplicates_and_size_are_rejected(options):
    with pytest.raises(click.BadParameter):
        validate("scontrol", options)


@pytest.mark.parametrize("resource", ["jobs", "nodes", "partitions", "reservations"])
def test_legacy_guard_before_preview(resource, slurm_features):
    slurm_features["tools"]["scontrol"]["version"] = "24.05.5"
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["update", resource, "42", "KV={}", "--dry-run"]
        )
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        with pytest.raises(features.UnsupportedFeature):
            features.run_slurm(["scontrol", "update", "NodeName=n1", "KV={}"])
    run.assert_not_called()


@pytest.mark.parametrize("cls", [Job, Node, Partition, Reservation])
def test_direct_preview_validates_metadata(cls):
    with patch("subprocess.run") as run, pytest.raises(click.BadParameter):
        cls.update("42", dry_run=True, KV="[]")
    run.assert_not_called()


def test_job_multiple_options_are_separate_arguments():
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as run:
        Job.update("42", comment="A B", KV='{"x":"y=z"}')
    assert run.call_args.args[0] == [
        "scontrol",
        "update",
        "jobid=42",
        "comment=A B",
        'KV={"x":"y=z"}',
    ]


def test_reservation_create_applies_and_rejects_partial_create_operators():
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as run:
        Reservation.create("maintenance", nodes="n1", KV='{"ticket":42}')
        assert run.call_args.args[0] == [
            "scontrol",
            "create",
            "reservation",
            "name=maintenance",
            "nodes=n1",
            'kv={"ticket":42}',
        ]
        run.reset_mock()
        Reservation.create("maintenance", nodes="n1", **{"users+": "alice"})
        run.assert_not_called()


@pytest.mark.parametrize(
    "resource,extra",
    [("nodes", ["state=future"]), ("partitions", []), ("reservations", ["nodes=n1"])],
)
def test_create_metadata_and_preview(resource, extra):
    with patch(
        "subprocess.run", return_value=subprocess.CompletedProcess([], 0, "", "")
    ) as run:
        result = CliRunner().invoke(
            main, ["create", resource, "test", *extra, 'KV={"x":1}']
        )
        assert result.exit_code == 0, result.output
        assert any(arg.lower() == 'kv={"x":1}' for arg in run.call_args.args[0])
        run.reset_mock()
        result = CliRunner().invoke(
            main, ["create", resource, "test", *extra, 'KV={"x":1}', "--dry-run"]
        )
        assert result.exit_code == 0, result.output
        run.assert_not_called()


@pytest.mark.parametrize(
    "cls,resource",
    [
        (Job, "jobs"),
        (Node, "nodes"),
        (Partition, "partitions"),
        (Reservation, "reservations"),
    ],
)
def test_profile_metadata_discovery_and_json_rendering(cls, resource):
    assert "kv" in cls.get_profile_fields()
    assert "kv" in RESOURCE_FIELDS[resource]
    metadata = {"set": True, "number": 4, "label": "a;b", "nested": [False, None]}
    assert json.loads(format_with_template("{kv}", {"kv": metadata})) == metadata
    assert format_with_template("{kv}", {}) == "-"


def test_partition_text_parser_preserves_json_with_spaces_and_assignments():
    metadata = {"label": "A B State=DOWN", "nested": {"set": False}, "q": 'a"b'}
    data = Resource.partitions2json(
        "PartitionName=gpu State=UP\n   KV=" + json.dumps(metadata) + "\n"
    )
    assert data["gpu"]["kv"] == metadata
    assert data["gpu"]["State"] == "UP"


def test_sacct_kv_retrieval_and_guards(slurm_features):
    with patch(
        "subprocess.run",
        return_value=subprocess.CompletedProcess([], 0, '{"project":"A"}\n', ""),
    ) as run:
        result = CliRunner().invoke(main, ["sacct", "--kv", "--jobs", "42"])
        assert result.exit_code == 0, result.output
        assert result.output == '{"project":"A"}\n'
        assert run.call_args.args[0] == ["sacct", "--jobs=42", "--kv"]
        run.reset_mock()
        result = CliRunner().invoke(main, ["sacct", "--kv"])
        assert result.exit_code != 0
        run.assert_not_called()
        slurm_features["tools"]["sacct"]["options"].remove("--kv")
        result = CliRunner().invoke(main, ["sacct", "--kv", "-j", "42", "--dry-run"])
        assert result.exit_code != 0
        assert "recheck-features" in result.output
        run.assert_not_called()


@pytest.mark.parametrize("resource", ["jobs", "nodes", "partitions", "reservations"])
def test_native_metadata_failure_is_nonzero_without_fallback(resource):
    error = subprocess.CalledProcessError(
        1, "scontrol", stderr="JSON patch test failed"
    )
    with patch("subprocess.run", side_effect=error) as run:
        result = CliRunner().invoke(main, ["update", resource, "42", "KVPatch=[]"])
    assert result.exit_code != 0
    assert "JSON patch test failed" in result.output
    run.assert_called_once()


def test_metadata_missing_client_error_is_readable():
    with patch("subprocess.run", side_effect=FileNotFoundError()):
        result = CliRunner().invoke(main, ["update", "nodes", "n1", "KV={}"])
    assert result.exit_code != 0
    assert "scontrol not found" in result.output


def test_conditional_metadata_does_not_treat_set_as_slurm_optional_number():
    value = {"set": False, "label": "visible"}
    assert (
        json.loads(format_with_template("{?kv {kv}}", {"kv": value}).strip()) == value
    )


@pytest.mark.parametrize("resource", ["nodes", "partitions", "reservations"])
def test_create_patch_is_rejected_even_in_preview(resource):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["create", resource, "test", "KVPatch=[]", "--dry-run"]
        )
    assert result.exit_code != 0
    run.assert_not_called()


def test_reservation_direct_create_preview_is_non_executing():
    with patch("subprocess.run") as run:
        Reservation.create("test", nodes="n1", KV="{}", dry_run=True)
    run.assert_not_called()


@pytest.mark.parametrize(
    "resource,cls",
    [("nodes", Node), ("partitions", Partition), ("reservations", Reservation)],
)
def test_resource_json_output_retains_metadata(resource, cls, capsys):
    metadata = {"set": False, "number": 2, "list": [True, None, {"a": "b"}]}
    cls.show(data={"test": {"kv": metadata}}, style="json")
    output = json.loads(capsys.readouterr().out)
    assert output["test"]["kv"] == metadata


@pytest.mark.parametrize("cls", [Job, Node, Partition, Reservation])
def test_completion_uses_saved_version(cls, slurm_features):
    script = cls.generate_autocomplete_options()
    assert "kv=" in script and "kvpatch=" in script
    slurm_features["tools"]["scontrol"]["version"] = "24.05.5"
    script = cls.generate_autocomplete_options()
    assert "kv=" not in script and "kvpatch=" not in script
