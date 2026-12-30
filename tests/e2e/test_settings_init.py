"""Run the installed CLI in a disposable home with no external services."""

import stat
import sys
import tomllib
from pathlib import Path

from sbx_tools.core.process import run


def test_settings_init_preserves_user_edits_when_repeated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SBX_TOOLS_SETTINGS", raising=False)
    executable = Path(sys.executable).with_name("sbx-tools")
    destination = tmp_path / ".config/sbx-tools/config.toml"

    created = run(executable, "settings", "init", capture_output=True, text=True)
    assert created.returncode == 0
    assert created.stdout == ""
    assert created.stderr == f"INFO: Created {destination}; edit before use.\n"
    assert tomllib.loads(destination.read_text())["defaults"]["base_branch"] == "main"
    assert stat.S_IMODE(destination.stat().st_mode) == 0o600

    edited = '[defaults]\nbase_branch = "custom"\n'
    destination.write_text(edited)
    repeated = run(
        executable, "settings", "init", check=False, capture_output=True, text=True
    )
    assert repeated.returncode == 1
    assert repeated.stdout == ""
    assert "File exists" in repeated.stderr
    assert str(destination) in repeated.stderr
    assert destination.read_text() == edited
