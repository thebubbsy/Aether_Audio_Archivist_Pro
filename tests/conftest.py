"""Shared pytest fixtures — ensures tests never trigger network or real user-dir writes."""

import pytest


@pytest.fixture(autouse=True)
def _isolate_data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("AETHER_DATA_DIR", str(tmp_path / "aether_data"))
