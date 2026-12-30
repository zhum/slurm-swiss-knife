"""Shares display across old/new Slurm schemas without changing raw JSON."""

import copy
import json
from unittest.mock import patch

import pytest

from slurm_cli.utils.associations import Association


@pytest.mark.parametrize(
    "value,expected",
    [
        (100, "100"),
        (0, "0"),
        (None, "-"),
        ({"set": True, "number": 100}, "100"),
        ({"set": True, "number": 0}, "0"),
        ({"set": False, "number": 100}, "-"),
        ({}, "-"),
        ({"set": True}, "-"),
        ({"infinite": True, "set": True, "number": 99}, "default"),
        ({"parent": True, "infinite": True, "set": True, "number": 99}, "parent"),
        ({"parent": True}, "parent"),
    ],
)
def test_shares_display(value, expected):
    row = {"shares_raw": value}
    original = copy.deepcopy(row)
    assert Association._format_value(row, "shares_raw") == expected
    assert row == original


@pytest.mark.parametrize(
    "style,profile",
    [
        ("pretty", "associations.columns=shares_raw"),
        ("csv", "associations.columns=shares_raw"),
        ("pretty", "associations.template={shares_raw}"),
    ],
)
def test_shares_rendering_paths(style, profile, capsys):
    rows = [
        {"account": "a", "shares_raw": v}
        for v in ({"parent": True}, {"infinite": True}, {"set": True, "number": 0})
    ]
    with patch("subprocess.run") as run:
        run.return_value.stdout = json.dumps({"associations": rows})
        Association.show(style=style, profile_str=profile)
    text = capsys.readouterr().out
    assert "parent" in text and "default" in text and "0" in text
    assert "{'" not in text


def test_raw_shares_json_is_preserved():
    from slurm_cli.utils.associations import console

    data = {
        "associations": [
            {
                "account": "a",
                "shares_raw": {
                    "parent": True,
                    "infinite": False,
                    "set": False,
                    "number": 0,
                },
            }
        ]
    }
    with patch("subprocess.run") as run, patch.object(console, "print_json") as output:
        run.return_value.stdout = json.dumps(data)
        Association.show(style="json")
    assert json.loads(output.call_args.args[0]) == data
