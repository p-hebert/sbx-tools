"""Validate identifiers and paths before filesystem or subprocess operations."""

import re
from pathlib import PurePosixPath

CONFIG_NAME_PATTERN = r"[a-z0-9][a-z0-9-]{0,79}"


class ToolError(RuntimeError):
    """A failed application precondition with a user-facing explanation."""


class Cancelled(ToolError):
    """An explicit refusal or end of input; no affirmative action authorized."""


def require(condition, message):
    """Raise ToolError when an application precondition is false."""
    if not condition:
        raise ToolError(message)


def validate_project_name(value):
    """Validate a project or artifact path component; reject traversal and unsafe characters."""
    require(
        isinstance(value, str)
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}", value) is not None
        and value not in {".", ".."},
        f"Invalid name: {value!r}",
    )
    return value


def validate_sandbox_name(value):
    """Validate a sandbox name before passing it to sbx or using it in a host path."""
    require(
        isinstance(value, str)
        and re.fullmatch(r"[a-z][a-z0-9-]{0,79}", value) is not None,
        f"Invalid sandbox name: {value!r}",
    )
    return value


def fail(message):
    """Raise ValueError for malformed configuration content."""
    raise ValueError(message)


def validate_config_name(value):
    """Validate a lowercase configuration profile, skill or MCP identifier."""
    if not isinstance(value, str) or not re.fullmatch(CONFIG_NAME_PATTERN, value):
        fail(f"Invalid name: {value!r}")

    return value


def validate_config_names(value):
    """Validate a list of distinct configuration identifiers, preserving its order."""
    if not isinstance(value, list) or len(set(map(str, value))) != len(value):
        fail("Expected a list of unique names")

    return [validate_config_name(x) for x in value]


def is_safe_config_path(path):
    """Return whether a relative configuration path is permitted for export.

    Reject traversal, common credential filenames, private key extensions and generated
    state directories. This is a filename guard, not a secret scanner.
    """
    parts = PurePosixPath(path).parts
    return (
        bool(parts)
        and not path.startswith("/")
        and ".." not in parts
        and all(
            part
            not in (".git", ".codex", ".claude", ".venv", "node_modules", "__pycache__")
            and not part.startswith(".env")
            and part not in ("auth.json", "credentials.json", ".claude.json")
            and not part.lower().endswith((".pem", ".key", ".p12", ".pfx"))
            for part in parts
        )
    )
