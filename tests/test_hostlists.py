"""All hostlist consumers must expand the same multidimensional names."""

from unittest.mock import patch

import click
import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils.base_resource import BaseSlurmResource
from slurm_cli.utils.events import expand_node_ranges
from slurm_cli.utils.node_filter import _expand_node_list, resolve_node_filters

EXPANDERS = [_expand_node_list, expand_node_ranges, BaseSlurmResource.expand_nodenames]
NAMES = {f"rack{r}n{n:02}" for r in (1, 2) for n in (1, 2)}


@pytest.mark.parametrize("expand", EXPANDERS)
@pytest.mark.parametrize(
    "pattern,expected",
    [
        ("rack[1-2]n[01-02]", NAMES),
        (
            "rack[1-2]n[01,03-04]-gpu,node7",
            {f"rack{r}n{n:02}-gpu" for r in (1, 2) for n in (1, 3, 4)} | {"node7"},
        ),
        ("node[9-11]", {"node9", "node10", "node11"}),
        (
            "rack[01-02]n[3-4]p[0-1]",
            {f"rack{r:02}n{n}p{p}" for r in (1, 2) for n in (3, 4) for p in (0, 1)},
        ),
    ],
)
def test_hostlist_expansion(expand, pattern, expected):
    assert set(expand(pattern)) == expected


@pytest.mark.parametrize("expand", EXPANDERS)
@pytest.mark.parametrize(
    "pattern",
    [
        "rack[1-2",
        "rack1]",
        "rack[[1-2]]",
        "rack[2-1]",
        "rack[a-b]",
        "rack[]",
        "rack[1,,2]",
    ],
)
def test_invalid_hostlists_are_rejected(expand, pattern):
    with pytest.raises(click.BadParameter, match="hostlist"):
        expand(pattern)


def test_list_api_preserves_input_order():
    assert BaseSlurmResource.expand_nodenames("n[9-10],n2") == ["n9", "n10", "n2"]


def test_multidimensional_exclusion_is_applied():
    with patch(
        "slurm_cli.utils.node_filter.resolve_node_filter", return_value="rack[2]n[02]"
    ):
        nodes, _ = resolve_node_filters(["rack[1-2]n[01-02]", "not:reservation=maint"])
    assert nodes == NAMES - {"rack2n02"}


def test_drain_targets_expanded_names():
    with patch("subprocess.run") as native:
        native.return_value.stdout = ""
        result = CliRunner().invoke(
            main, ["drain", "rack[1-2]n[01-02]", "reason=maintenance"]
        )
    assert result.exit_code == 0, result.output
    native.assert_called_once()
    argv = native.call_args.args[0]
    names = next(
        arg.split("=", 1)[1] for arg in argv if arg.lower().startswith("nodename=")
    )
    assert set(names.split(",")) == NAMES


def test_invalid_hostlist_never_drains():
    with patch("subprocess.run") as native:
        result = CliRunner().invoke(main, ["drain", "rack[1-2", "reason=maintenance"])
    assert result.exit_code != 0
    native.assert_not_called()
