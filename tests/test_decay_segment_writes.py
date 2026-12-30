"""Native decay half-life and segment defaults preserve units and legacy safety."""

from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils import features
from slurm_cli.utils.associations import ASSOCIATION_SET_OPTIONS, Association
from slurm_cli.utils.partitions import Partition
from slurm_cli.utils.qos import QOS_OPTIONS, Qos


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    report = {
        "tools": {
            tool: {
                "status": "ok",
                "version": "26.11.1",
                "commands": [],
                "options": [],
                "checks": {},
                "json": {},
            }
            for tool in features.TOOLS
        }
    }
    monkeypatch.setattr(features, "get_features", lambda: report)
    monkeypatch.setattr(features, "supports", lambda argv: True)
    return report


@pytest.mark.parametrize("resource", ["accounts", "associations", "users", "qos"])
@pytest.mark.parametrize(
    "value", ["cpu=0", "cpu=-1", "cpu=90,gres/gpu=30-0", "cpu=1:30", "cpu=2:00:00"]
)
def test_decay_cli_writes(resource, value):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main,
            [
                "update",
                resource,
                "demo",
                "TresDecayHalfLife=" + value,
            ],
        )
    assert result.exit_code == 0, result.output
    run.assert_called_once()
    assert ("tresdecayhalflife=" + value) in [
        arg.lower() for arg in run.call_args.args[0]
    ]


@pytest.mark.parametrize("resource", ["associations", "qos"])
def test_decay_where_set(resource):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main,
            [
                "update",
                resource,
                "name=demo",
                "set",
                "TresDecayHalfLife=cpu=0,gres/gpu=-1",
            ],
        )
    assert result.exit_code == 0, result.output
    assert "TresDecayHalfLife=cpu=0,gres/gpu=-1" in run.call_args.args[0]


@pytest.mark.parametrize("resource", ["associations", "qos"])
def test_decay_create(resource):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main,
            [
                "create",
                resource,
                "demo",
                "account=science",
                "TresDecayHalfLife=cpu=0",
            ],
        )
    assert result.exit_code == 0, result.output
    assert "TresDecayHalfLife=cpu=0" in run.call_args.args[0]


@pytest.mark.parametrize(
    "option",
    [
        "TresDecayHalfLife=cpu=INFINITE",
        "TresDecayHalfLife=cpu=UNLIMITED",
        "TresDecayHalfLife=cpu=-2",
        "TresDecayHalfLife=cpu+=60",
        "TresDecayHalfLife+=cpu=60",
        "TresDecayHalfLife-=cpu=60",
        "TresDecayHalfLife=cpu",
        "TresDecayHalfLife=cpu=1,",
        "TresDecayHalfLife=",
    ],
)
@pytest.mark.parametrize("action", ["create", "update"])
def test_invalid_decay_blocks_all_writes(action, option):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(main, [action, "qos", "demo", option])
    assert result.exit_code != 0, result.output
    run.assert_not_called()


@pytest.mark.parametrize("action", ["create", "update"])
@pytest.mark.parametrize("size", ["0", "8", "65534"])
def test_partition_segment_size(action, size):
    with patch("subprocess.run") as run:
        run.return_value.stdout = ""
        result = CliRunner().invoke(
            main, [action, "partitions", "demo", "DefSegmentSize=" + size]
        )
    assert result.exit_code == 0, result.output
    assert "defsegmentsize=" + size in run.call_args.args[0]


@pytest.mark.parametrize("size", ["-1", "65535", "2.5", "bad", ""])
def test_invalid_segment_size(size):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["update", "partitions", "demo", "defsegmentsize=" + size]
        )
    assert result.exit_code != 0, result.output
    run.assert_not_called()


@pytest.mark.parametrize("version", ["24.05.5", "26.05.2", None])
@pytest.mark.parametrize(
    "resource,option",
    [
        ("qos", "TresDecayHalfLife=cpu=0"),
        ("partitions", "defsegmentsize=8"),
    ],
)
def test_new_setters_block_older_or_unknown_clients(
    version, resource, option, slurm_features
):
    for info in slurm_features["tools"].values():
        info["version"] = version
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, ["update", resource, "demo", option, "--dry-run"]
        )
    assert result.exit_code != 0, result.output
    assert "recheck-features" in result.output
    run.assert_not_called()


@pytest.mark.parametrize(
    "resource,option",
    [
        ("qos", "TresDecayHalfLife=cpu=0"),
        ("partitions", "defsegmentsize=8"),
    ],
)
@pytest.mark.parametrize("action", ["create", "update"])
def test_new_setter_dry_runs(resource, option, action):
    with patch("subprocess.run") as run:
        result = CliRunner().invoke(
            main, [action, resource, "demo", option, "--dry-run"]
        )
    assert result.exit_code == 0, result.output
    assert "DRY RUN" in result.output
    run.assert_not_called()


def test_decay_metadata_and_completion():
    assert "TresDecayHalfLife" in ASSOCIATION_SET_OPTIONS
    assert "TresDecayHalfLife" in QOS_OPTIONS
    assert "tresdecayhalflife=" in Association.generate_autocomplete_options()
    assert "tresdecayhalflife=" in Qos.generate_autocomplete_options()
    assert "defsegmentsize=" in Partition.generate_autocomplete_options()


def test_segment_display_and_profile(capsys):
    assert "DefSegmentSize" in Partition.get_profile_fields()
    assert "defsegmentsize" in Partition.value_types
    Partition.show(
        data={"demo": {"DefSegmentSize": "8"}},
        profile_str="partitions.template=size={DefSegmentSize}",
    )
    assert capsys.readouterr().out.strip() == "size=8"


@pytest.mark.parametrize(
    "version,supported", [("24.05.5", False), ("26.11.1", True), (None, False)]
)
def test_new_write_completion_follows_saved_version(version, supported, slurm_features):
    from slurm_cli.utils.accounts import Account
    from slurm_cli.utils.users import User

    for info in slurm_features["tools"].values():
        info["version"] = version
    for resource in (Association, Qos, Account, User):
        assert (
            "tresdecayhalflife=" in resource.generate_autocomplete_options()
        ) == supported
    assert ("defsegmentsize=" in Partition.generate_autocomplete_options()) == supported


@pytest.mark.parametrize("resource", [Association, Qos])
def test_direct_api_rejects_invalid_decay(resource):
    import click

    with patch("subprocess.run") as run, pytest.raises(click.BadParameter):
        resource.update("demo", TresDecayHalfLife="cpu=INFINITE")
    run.assert_not_called()


@pytest.mark.parametrize(
    "kind", ["accounts", "associations", "users", "qos", "partitions"]
)
def test_direct_api_preview_still_validates_new_setters(kind):
    import click

    from slurm_cli.utils.accounts import Account
    from slurm_cli.utils.users import User

    resource = {
        "accounts": Account,
        "associations": Association,
        "users": User,
        "qos": Qos,
        "partitions": Partition,
    }[kind]
    options = (
        {"defsegmentsize": "65535"}
        if kind == "partitions"
        else {"TresDecayHalfLife": "cpu=INFINITE"}
    )
    with patch("subprocess.run") as run, pytest.raises(click.BadParameter):
        resource.update("demo", dry_run=True, **options)
    run.assert_not_called()


def test_new_setters_in_resource_help():
    from slurm_cli.utils.prefix_utils import get_resource_help

    for resource in ("accounts", "associations", "users", "qos", "partitions"):
        option = "defsegmentsize" if resource == "partitions" else "tresdecayhalflife"
        for action in ("create", "update"):
            assert option in get_resource_help(resource, action)["options"]
