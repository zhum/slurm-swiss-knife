"""Isolate existing Slurm unit mocks from capability discovery."""

import os
import shutil
import subprocess
from functools import lru_cache

import pytest
from click.testing import CliRunner


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    from slurm_cli.utils import features

    # Keep legacy unit mocks focused on the command under test, with the old query path.
    monkeypatch.setattr(
        features, "supports", lambda argv: "--only-job-state" not in argv
    )


@pytest.fixture
def complete(tmp_path):
    """Run the generated Bash completion with a private cache and no Slurm calls."""
    if not shutil.which("bash"):
        pytest.skip("bash not available")
    from slurm_cli.cli import main

    @lru_cache(maxsize=1)
    def completion_script():
        result = CliRunner().invoke(main, ["autocomplete"])
        assert result.exit_code == 0, result.output
        return result.stdout

    def candidates(*words):
        result = subprocess.run(
            ["bash", "-s", "--", str(tmp_path), "slurm-cli", *words],
            input=completion_script()
            + r"""
fixture_cache="$1"; shift
_slurm_cache_context() { _SLURM_CACHE_DIR="$fixture_cache"; }
COMP_WORDS=("$@")
COMP_CWORD=$(($# - 1))
COMPREPLY=()
_slurm_cli_initialize_autocomplete
printf '%s\n' "${COMPREPLY[@]}"
""",
            text=True,
            capture_output=True,
            check=True,
            timeout=5,
            env={"PATH": os.defpath, "SLURM_CLI_NO_CACHE_UPDATE": "1"},
        )
        return set(result.stdout.splitlines()) - {""}

    return candidates
