"""Display and discover optional node fields without changing native records."""

import copy
import csv
import io
import json
import subprocess

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils.nodes import Node
from slurm_cli.utils.profiles import RESOURCE_FIELDS
from tests.test_nodes import create_sample_node_data

# Synthetic records exercise the collected field types, not live workload values.
FIELDS = {
    "cert_flags": (["TOKEN_SET"], "TOKEN_SET"),
    "drained_tres": (
        [{"name": "gres/gpu", "count": 1}],
        '[{"name":"gres/gpu","count":1}]',
    ),
    "gres_chunks": ("gpu:1", "gpu:1"),
    "hres": ([{"name": "example", "count": 2}], '[{"name":"example","count":2}]'),
    "kv": ({"rack": "r1", "enabled": True}, '{"rack":"r1","enabled":true}'),
    "max_drained_tres": ("gres/gpu=1", "gres/gpu=1"),
    "parameters": (["example"], "example"),
    "suspend_time": ({"set": True, "infinite": False, "number": 300}, "300"),
    "tls_cert_last_renewal": (
        {"set": True, "infinite": False, "number": 1735689600},
        "1735689600",
    ),
    "topology": ("example-topology", "example-topology"),
}


def test_node_field_discovery():
    assert FIELDS.keys() <= Node.get_profile_fields().keys()
    assert FIELDS.keys() <= set(RESOURCE_FIELDS["nodes"])
    result = CliRunner().invoke(main, ["--list-fields", "nodes"])
    assert result.exit_code == 0, result.output
    for field in FIELDS:
        assert field in result.output


@pytest.mark.parametrize("field", FIELDS)
def test_node_field_template_and_csv(field, capsys):
    value, expected = FIELDS[field]
    data = {"node01": {field: value}}
    original = copy.deepcopy(data)
    Node.show(data=data, profile_str=f"nodes.template=value={{{field}}}")
    assert capsys.readouterr().out.strip() == f"value={expected}"
    Node.show(data=data, style="csv", profile_str=f"nodes.columns=name,{field}")
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out), delimiter=";"))
    assert rows[1] == ["node01", expected]
    assert data == original


@pytest.mark.parametrize("field", FIELDS)
def test_node_field_columns(field):
    from unittest.mock import patch

    value, expected = FIELDS[field]
    with patch("slurm_cli.utils.nodes.console.print") as output:
        Node.show_columns(nodes={"node01": {field: value}}, columns=["name", field])
    assert output.call_args.args[0].rows[0] is not None
    assert output.call_args.args[0].columns[1]._cells == [expected]


@pytest.mark.parametrize("field", ["suspend_time", "tls_cert_last_renewal"])
@pytest.mark.parametrize(
    "value, expected",
    [
        ({"set": True, "number": 0}, "0"),
        ({"set": False, "infinite": True, "number": 0}, "INFINITE"),
        ({"set": True, "infinite": True, "number": 99}, "INFINITE"),
        ({"set": False, "infinite": False, "number": 99}, ""),
        ({"set": True}, ""),
        ({}, ""),
        (None, ""),
        (0, "0"),
    ],
)
def test_node_numeric_flags(field, value, expected, capsys):
    Node.show_csv(nodes={"node01": {field: value}}, columns=["name", field])
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out), delimiter=";"))
    assert rows[1] == ["node01", expected]


@pytest.mark.parametrize("field", FIELDS)
def test_legacy_absent_node_field(field, capsys):
    data = {"node01": {"state": ["IDLE"]}}
    Node.show(data=data, profile_str=f"nodes.template=value={{{field}}}")
    assert capsys.readouterr().out.strip() == "value=-"
    Node.show_csv(nodes=data, columns=["name", field])
    assert list(csv.reader(io.StringIO(capsys.readouterr().out), delimiter=";"))[1] == [
        "node01",
        "",
    ]


@pytest.mark.parametrize("verbose", [False, True])
@pytest.mark.parametrize("new_version", [False, True])
def test_node_pretty_and_raw_json(verbose, new_version, capsys):
    data = create_sample_node_data()
    if new_version:
        for record in data.values():
            for field in ("external_sensors", "gres_drained", "power", "tres_weighted"):
                record.pop(field, None)
            record.update(
                {field: copy.deepcopy(value) for field, (value, _) in FIELDS.items()}
            )
    original = copy.deepcopy(data)
    Node.show(data=data, verbose=verbose)
    output = capsys.readouterr().out
    if new_version:
        assert "example-topology" in output
        assert "1735689600" in output
        assert "suspend_time: 300" in " ".join(output.split())
        assert "tls_cert_last_renewal: 1735689600" in " ".join(output.split())
    assert data == original
    Node.show(data=data, style="json")
    assert json.loads(capsys.readouterr().out) == original


@pytest.mark.parametrize("delimiter", [";", ",", "|"])
def test_node_structured_csv_round_trip(delimiter, capsys):
    value = {"note": 'r1;gpu,fast|"quoted"\nnext line'}
    Node.show_csv(
        nodes={"node01": {"kv": value}}, columns=["name", "kv"], delimiter=delimiter
    )
    rows = list(csv.reader(io.StringIO(capsys.readouterr().out), delimiter=delimiter))
    assert len(rows) == 2
    assert len(rows[1]) == 2
    assert json.loads(rows[1][1]) == value


def test_node_field_completion(tmp_path):
    result = CliRunner().invoke(main, ["autocomplete"])
    assert result.exit_code == 0
    path = tmp_path / "completion.sh"
    path.write_text(
        result.output
        + """
COMP_WORDS=(slurm-cli show nodes --format "")
COMP_CWORD=4
_slurm_cli_initialize_autocomplete
printf '%s\\n' "${COMPREPLY[@]}"
"""
    )
    completed = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    assert FIELDS.keys() <= set(completed.stdout.split())
