"""Settings precedence and explicit versus implicit file selection."""

import tomllib
from argparse import Namespace

import pytest

from sbx_tools.core.settings import Settings
from sbx_tools.core.validation import ToolError


@pytest.mark.parametrize(
    ("cli", "env", "project", "global_default", "expected"),
    [
        ("cli", "env", "project", "global", "cli"),
        (None, "env", "project", "global", "env"),
        (None, None, "project", "global", "project"),
        (None, None, None, "global", "global"),
        (None, None, None, None, "main"),
    ],
    ids=["cli", "environment", "project", "global", "fallback"],
)
def test_base_branch_uses_highest_priority_when_overrides_overlap(
    tmp_path, monkeypatch, cli, env, project, global_default, expected
):
    monkeypatch.delenv("SBX_BASE_BRANCH", raising=False)
    if env is not None:
        monkeypatch.setenv("SBX_BASE_BRANCH", env)

    raw = {}
    if global_default is not None:
        raw["defaults"] = {"base_branch": global_default}
    if project is not None:
        raw["projects"] = {"demo": {"base_branch": project}}

    settings = Settings(raw, tmp_path / "config.toml", Namespace(base=cli))
    branch = settings.get(
        "base_branch", "main", project="demo", env="SBX_BASE_BRANCH", arg="base"
    )
    assert branch == expected


def test_empty_settings_are_used_when_default_file_is_absent(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("SBX_TOOLS_SETTINGS", raising=False)
    settings = Settings.load(Namespace(settings_file=None))
    assert settings.file == tmp_path / ".config/sbx-tools/config.toml"
    assert settings.raw == {}
    assert not settings.file.exists()


@pytest.mark.parametrize("source", ["cli", "environment"])
def test_settings_fail_when_explicit_file_is_missing(tmp_path, monkeypatch, source):
    path = tmp_path / "missing.toml"
    if source == "environment":
        monkeypatch.setenv("SBX_TOOLS_SETTINGS", str(path))
    args = Namespace(settings_file=str(path) if source == "cli" else None)
    with pytest.raises(ToolError, match="^Settings file not found:") as exc:
        Settings.load(args)
    assert str(exc.value) == f"Settings file not found: {path}"
    assert not path.exists()


def test_settings_fail_when_toml_is_malformed(tmp_path):
    path = tmp_path / "bad.toml"
    path.write_text("[defaults\n")
    with pytest.raises(tomllib.TOMLDecodeError, match="Expected '\\]'"):
        Settings.load(Namespace(settings_file=str(path)))
    assert path.read_text() == "[defaults\n"
