"""CLI error handling without touching user settings or running tools."""

import os
import subprocess
from unittest.mock import patch

import pytest

from sbx_tools import cli
from sbx_tools.core.validation import Cancelled, ToolError


def test_argument_error_goes_to_stderr_when_subcommand_is_missing(capsys):
    with pytest.raises(SystemExit) as exc:
        cli.main(["project"])
    assert exc.value.code == 2
    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert "sbx-tools project: error:" in stderr
    assert "action" in stderr


@pytest.mark.parametrize(
    ("failure", "status", "diagnostic"),
    [
        (Cancelled("Cancelled"), 1, "Cancelled"),
        (ToolError("Invalid input"), 1, "sbx-tools: Invalid input"),
        (KeyboardInterrupt(), 130, "Interrupted."),
        (
            subprocess.CalledProcessError(17, ["example", "private-argument"]),
            1,
            "sbx-tools: external command failed (exit 17); inspect preceding output",
        ),
    ],
    ids=["cancelled", "precondition", "interrupt", "external-command"],
)
def test_cli_restores_umask_and_reports_safe_error_when_dispatch_fails(
    failure, status, diagnostic, caplog, capsys
):
    previous = os.umask(0o022)
    try:
        with patch.object(
            cli.settings_command, "dispatch", autospec=True, side_effect=failure
        ):
            assert cli.main(["settings", "init"]) == status
        assert os.umask(0o022) == 0o022
    finally:
        os.umask(previous)

    assert caplog.messages == [diagnostic]
    stdout, stderr = capsys.readouterr()
    assert stdout == ""
    assert "private-argument" not in stderr
