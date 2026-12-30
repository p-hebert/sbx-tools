"""Identifier and export checks at the boundary with paths and commands."""

import pytest

from sbx_tools.core.validation import (
    ToolError,
    is_safe_config_path,
    validate_config_name,
    validate_config_names,
    validate_project_name,
    validate_sandbox_name,
)


@pytest.mark.parametrize(
    ("validate", "value"),
    [
        (validate_project_name, "Demo_1.0"),
        (validate_sandbox_name, "demo-1"),
        (validate_config_name, "1-profile"),
    ],
    ids=["project", "sandbox", "profile"],
)
def test_name_is_preserved_when_valid(validate, value):
    assert validate(value) == value
    assert validate("a" * 80) == "a" * 80


@pytest.mark.parametrize(
    ("validate", "error", "reason"),
    [
        (validate_project_name, ToolError, "Invalid name"),
        (validate_sandbox_name, ToolError, "Invalid sandbox name"),
        (validate_config_name, ValueError, "Invalid name"),
    ],
    ids=["project", "sandbox", "profile"],
)
@pytest.mark.parametrize(
    "value",
    ["", "../other", "/root", "-flag", "a" * 81, None],
    ids=["empty", "traversal", "absolute", "option", "too-long", "non-string"],
)
def test_name_is_rejected_when_unsafe(validate, error, reason, value):
    with pytest.raises(error, match=f"^{reason}:") as exc:
        validate(value)
    assert str(exc.value) == f"{reason}: {value!r}"


@pytest.mark.parametrize("value", ["Demo", "1demo", "a.b", "a_b"])
def test_sandbox_name_is_rejected_when_outside_sandbox_alphabet(value):
    with pytest.raises(ToolError, match="^Invalid sandbox name:"):
        validate_sandbox_name(value)


def test_config_names_keep_order_when_distinct():
    assert validate_config_names(["second", "first"]) == ["second", "first"]


@pytest.mark.parametrize(
    "names", ["demo", ["demo", "demo"]], ids=["scalar", "duplicate"]
)
def test_config_names_are_rejected_when_list_is_invalid(names):
    with pytest.raises(ValueError, match="^Expected a list of unique names$"):
        validate_config_names(names)


@pytest.mark.parametrize(
    "path",
    [
        "",
        "/instructions.md",
        "profiles/../instructions.md",
        "profiles/.git/config",
        "profiles/.codex/settings.toml",
        "profiles/.claude/settings.json",
        "profiles/.venv/bin/tool",
        "profiles/node_modules/tool",
        "__pycache__/module.pyc",
        "profiles/.env.local",
        "profiles/auth.json",
        "profiles/credentials.json",
        "profiles/.claude.json",
        "profiles/cert.PEM",
        "profiles/id.key",
        "profiles/key.p12",
        "profiles/key.pfx",
    ],
)
def test_export_is_denied_when_path_is_unsafe(path):
    assert is_safe_config_path(path) is False


@pytest.mark.parametrize("path", ["AGENTS.md", "skills/demo/SKILL.md", "docs/key.md"])
def test_export_is_allowed_when_path_is_ordinary(path):
    assert is_safe_config_path(path) is True
