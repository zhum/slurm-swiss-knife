"""Optional association, QoS and user fields from newer accounting schemas."""

import copy
import json
import subprocess
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from slurm_cli.cli import main
from slurm_cli.utils.associations import Association
from slurm_cli.utils.profiles import RESOURCE_FIELDS
from slurm_cli.utils.qos import Qos
from slurm_cli.utils.users import User

CASES = [
    (
        Association,
        "associations",
        "tres_decay_half_life",
        "tres.decay.half_life",
        "tres",
    ),
    (Qos, "qos", "max_jobs_count", "limits.max.jobs.count", "number"),
    (Qos, "qos", "max_tres_minutes_total", "limits.max.tres.minutes.total", "tres"),
    (Qos, "qos", "tres_decay_half_life", "limits.tres.decay.half_life", "tres"),
    (User, "users", "default_qos", "default.qos", "id"),
]


def record_at(path, value):
    record = {"name": "demo", "account": "demo"}
    target = record
    keys = path.split(".")
    for key in keys[:-1]:
        target = target.setdefault(key, {})
    target[keys[-1]] = value
    return record


@pytest.mark.parametrize("resource,kind,field,path,value_type", CASES)
def test_accounting_field_discovery(resource, kind, field, path, value_type):
    assert field in resource.get_profile_fields()
    assert field in RESOURCE_FIELDS[kind]
    result = CliRunner().invoke(main, ["--list-fields", kind])
    assert result.exit_code == 0, result.output
    assert field in result.output


@pytest.mark.parametrize("resource,kind,field,path,value_type", CASES)
@pytest.mark.parametrize("style", ["csv", "pretty", "template"])
def test_accounting_field_rendering(
    resource, kind, field, path, value_type, style, capsys
):
    if value_type == "tres":
        value, expected = [{"type": "gres", "name": "gpu", "count": 0}], "gres/gpu=0"
    elif value_type == "number":
        value, expected = {"set": True, "infinite": False, "number": 0}, "0"
    else:
        value, expected = 0, "0"
    record = record_at(path, value)
    data = {kind: [record]}
    original = copy.deepcopy(data)
    profile = (
        f"{kind}.template=value={{{field}}}"
        if style == "template"
        else f"{kind}.columns={field}"
    )
    with patch("subprocess.run") as run:
        run.return_value.stdout = json.dumps(data)
        resource.show(
            style="pretty" if style == "template" else style, profile_str=profile
        )
    text = capsys.readouterr().out
    if style == "template":
        assert text.strip() == f"value={expected}"
    elif style == "csv":
        assert text.splitlines()[1] == expected
    else:
        assert expected in text
    assert data == original


@pytest.mark.parametrize("resource,kind,field,path,value_type", CASES)
@pytest.mark.parametrize("empty", ["absent", None, {}, []])
def test_accounting_fields_legacy_and_empty(
    resource, kind, field, path, value_type, empty, capsys
):
    record = (
        {"name": "demo", "account": "demo"}
        if empty == "absent"
        else record_at(path, empty)
    )
    with patch("subprocess.run") as run:
        run.return_value.stdout = json.dumps({kind: [record]})
        resource.show(profile_str=f"{kind}.template=value={{{field}}}")
    assert capsys.readouterr().out.strip() == "value=-"


@pytest.mark.parametrize(
    "value,expected",
    [
        ({"set": True, "number": 12}, "12"),
        ({"set": False, "number": 12}, "-"),
        ({"infinite": True, "set": True, "number": 0}, "INFINITE"),
        ({"set": True}, "-"),
        (0, "0"),
    ],
)
def test_qos_job_count_flags(value, expected):
    record = record_at("limits.max.jobs.count", value)
    assert Qos._prepare_template_data(record)["max_jobs_count"] == expected


@pytest.mark.parametrize(
    "resource,kind,field,path,value_type",
    [case for case in CASES if case[-1] == "tres"],
)
def test_tres_identity_and_counts(resource, kind, field, path, value_type, capsys):
    record = record_at(
        path,
        [
            {"type": "cpu", "name": "", "count": 30},
            {"type": "gres", "name": "gpu", "count": 0},
            {"id": 1001, "count": 4},
        ],
    )
    with patch("subprocess.run") as run:
        run.return_value.stdout = json.dumps({kind: [record]})
        resource.show(profile_str=f"{kind}.template={{{field}}}")
    assert capsys.readouterr().out.strip() == "cpu=30,gres/gpu=0,1001=4"


@pytest.mark.parametrize("resource,kind,field,path,value_type", CASES)
def test_native_accounting_json(resource, kind, field, path, value_type, capsys):
    value = [{"type": "gres", "name": "gpu", "count": 0}] if value_type == "tres" else 0
    data = {kind: [record_at(path, value)]}
    with patch("subprocess.run") as run:
        run.return_value.stdout = json.dumps(data)
        resource.show(style="json")
    assert json.loads(capsys.readouterr().out) == data


@pytest.mark.parametrize("kind", ["associations", "qos", "users"])
def test_accounting_field_completion(kind, tmp_path):
    result = CliRunner().invoke(main, ["autocomplete"])
    assert result.exit_code == 0
    path = tmp_path / "complete.sh"
    path.write_text(
        result.output
        + f"""
COMP_WORDS=(slurm-cli show {kind} --format "")
COMP_CWORD=4
_slurm_cli_initialize_autocomplete
printf '%s\\n' "${{COMPREPLY[@]}}"
"""
    )
    completed = subprocess.run(
        ["bash", str(path)], capture_output=True, text=True, check=True
    )
    assert {field for _, resource, field, _, _ in CASES if resource == kind} <= set(
        completed.stdout.split()
    )
