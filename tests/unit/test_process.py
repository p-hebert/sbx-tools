"""Consent and filesystem safeguards around external operations."""

import stat
import subprocess
from unittest.mock import call, patch

import pytest

from sbx_tools.core.process import confirm, private_dir, run
from sbx_tools.core.validation import Cancelled, ToolError


@pytest.mark.parametrize("answer", ["y", " YES "])
def test_confirmation_returns_when_approved(answer):
    with patch("builtins.input", return_value=answer) as prompt:
        assert confirm("Proceed?") is None
    prompt.assert_called_once_with("Proceed? [y/N] ")


@pytest.mark.parametrize(
    ("answer", "reason"),
    [
        ("n", "Cancelled"),
        ("no", "Cancelled"),
        ("", "Cancelled"),
        (EOFError(), "Cancelled (no input)"),
    ],
    ids=["short-no", "no", "empty", "eof"],
)
def test_confirmation_is_denied_when_approval_is_absent(answer, reason):
    with (
        patch("builtins.input", side_effect=[answer]) as prompt,
        pytest.raises(Cancelled, match="^Cancelled") as exc,
    ):
        confirm("Proceed?")
    assert str(exc.value) == reason
    prompt.assert_called_once_with("Proceed? [y/N] ")


def test_confirmation_reprompts_when_invalid_input_precedes_refusal(caplog):
    with (
        patch("builtins.input", side_effect=["maybe", "no"]) as prompt,
        pytest.raises(Cancelled, match="^Cancelled$"),
    ):
        confirm("Proceed?")
    assert prompt.call_args_list == [call("Proceed? [y/N] ")] * 2
    assert caplog.messages == ["Please enter y/yes or n/no (default: no)."]


def test_confirmation_skips_prompt_when_routine_approval_is_supplied():
    with patch("builtins.input") as prompt:
        confirm("Proceed?", yes=True)
    prompt.assert_not_called()


def test_private_directory_restricts_permissions_when_reused(tmp_path):
    directory = tmp_path / "state"
    assert private_dir(directory) == directory
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700

    directory.chmod(0o755)
    private_dir(directory)
    assert stat.S_IMODE(directory.stat().st_mode) == 0o700


def test_private_directory_leaves_target_unchanged_when_path_is_symlink(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    target.chmod(0o755)
    link = tmp_path / "link"
    link.symlink_to(target)
    with pytest.raises(ToolError, match="^Refusing symlinked directory:"):
        private_dir(link)
    assert link.is_symlink()
    assert stat.S_IMODE(target.stat().st_mode) == 0o755


def test_run_preserves_arguments_when_paths_contain_shell_characters(tmp_path):
    path = tmp_path / "name with spaces; $var"
    with patch("sbx_tools.core.process.subprocess.run", autospec=True) as execute:
        run("example", path, stdout=subprocess.PIPE)
    execute.assert_called_once_with(
        ["example", str(path)], check=True, stdout=subprocess.PIPE
    )
