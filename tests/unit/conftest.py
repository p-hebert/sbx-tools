"""Disposable host settings for command and service tests."""

import os
from argparse import Namespace

import pytest

from sbx_tools.core.settings import Settings


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for name in os.environ.copy():
        if name.startswith("SBX_") or name in {"AI_CONFIG_ROOT", "EDITOR"}:
            monkeypatch.delenv(name)
    return Settings({}, tmp_path / "settings.toml", Namespace())
