"""Isolate existing Slurm unit mocks from capability discovery."""

import pytest


@pytest.fixture(autouse=True)
def slurm_features(monkeypatch):
    from slurm_cli.utils import features

    # Keep legacy unit mocks focused on the command under test, with the old query path.
    monkeypatch.setattr(
        features, "supports", lambda argv: "--only-job-state" not in argv
    )
