"""Exercise the live smoke harness without creating a sandbox."""

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest
import test_t3_worktrees_live as smoke

from sbx_tools.core.validation import ToolError


@pytest.fixture
def project(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    return smoke.LiveProject("sbx-tools")


def test_thread_selects_codex_model_without_overriding_workspace(project, monkeypatch):
    selection = (
        "--provider",
        "codex",
        "--model",
        "gpt-6.1-terra",
        "--option",
        "reasoningEffort=low",
    )

    def launch(*args, **kwargs):
        assert "--worktree" not in args and "--branch" not in args
        offset = args.index("--provider") if "--provider" in args else len(args)
        if args[offset : offset + len(selection)] != selection:
            return subprocess.CompletedProcess(
                args,
                1,
                stderr=b"Pass modelSelection: the project has no default model.\n",
            )
        return subprocess.CompletedProcess(args, 0)

    project.primary = "/guest/clone"
    guest = Mock(side_effect=launch)
    monkeypatch.setattr(project, "guest", guest)
    project.thread("ST-02 first commit", "first.txt", "first")
    guest.assert_called_once()


def test_install_logs_script_and_shows_only_approval_prompts(project, capsys):
    project.command = (
        sys.executable,
        "-c",
        """
import sys
assert sys.argv[-1] == "--yes"
print("Temporarily allow installer and release hosts in this sandbox? [y/N] ", end="", flush=True)
print("INSTALLER SCRIPT CONTENTS")
print("Execute displayed upstream installer inside VM? [y/N] ", end="", flush=True)
""",
    )

    project.install("t3", "install", project.vm)

    console = capsys.readouterr().out
    assert "Temporarily allow installer and release hosts in this sandbox?" in console
    assert "Execute displayed upstream installer inside VM?" in console
    assert "INSTALLER SCRIPT CONTENTS" not in console
    assert "INSTALLER SCRIPT CONTENTS" in (project.root / "install.log").read_text()


@pytest.mark.parametrize("failure_phase", ["provision", "test"])
def test_live_fixture_attempts_cleanup_when_provision_or_test_fails(
    monkeypatch, failure_phase
):
    project = Mock()
    error = RuntimeError("synthetic failure")
    if failure_phase == "provision":
        project.provision.side_effect = error
    monkeypatch.setattr(smoke, "LiveProject", Mock(return_value=project))
    monkeypatch.setattr(smoke.os, "isatty", lambda _fd: True)
    monkeypatch.setattr(smoke.shutil, "which", lambda _command: "/sandbox/sbx")
    monkeypatch.setattr(smoke, "capture", lambda *args, **kwargs: "setup evidence")

    with pytest.raises(RuntimeError, match="synthetic failure"):
        fixture = smoke.live_project.__wrapped__(monkeypatch)
        assert next(fixture) is project
        fixture.throw(error)

    project.cleanup.assert_called_once_with()


def prepare_failed_provisioning(project):
    project.reserved = True
    project.identity = None
    project.record.parent.mkdir(parents=True)
    project.record.write_text(
        json.dumps(
            {
                "repo": str(project.source),
                "stage": str(project.stage),
                "sandbox": project.vm,
                "sandbox_id": None,
            }
        )
    )
    project.record.with_suffix(".lock").touch()


@pytest.mark.parametrize(
    ("usage", "flag", "stdin"),
    [
        ("Usage: sbx rm [--force] <name>", "--force", {}),
        ("Usage: sbx rm [--yes] <name>", "--yes", {}),
        ("Usage: sbx rm <name>", None, {"input": "y\n", "text": True}),
    ],
    ids=["force-flag", "yes-flag", "confirmation-input"],
)
def test_cleanup_removes_verified_vm_when_provisioning_fails_before_checkpoint(
    project, monkeypatch, usage, flag, stdin
):
    prepare_failed_provisioning(project)
    observed = Mock(side_effect=[project.vm, usage, ""])
    remove = Mock()
    inspect = Mock(return_value="fixture-vm")
    monkeypatch.setattr(smoke, "capture", observed)
    monkeypatch.setattr(smoke, "inspect_project", inspect)
    monkeypatch.setattr(smoke, "run", remove)

    project.cleanup()

    inspect.assert_called_once_with(project.vm, project.stage, expected_id=None)
    flags = (flag,) if flag else ()
    remove.assert_called_once_with(
        "sbx", "rm", *flags, project.vm, timeout=120, **stdin
    )
    assert not project.record.exists()
    assert not project.record.with_suffix(".lock").exists()
    assert not project.scratch.exists()


def test_cleanup_refuses_to_remove_vm_when_mount_verification_fails(
    project, monkeypatch
):
    prepare_failed_provisioning(project)
    monkeypatch.setattr(smoke, "capture", Mock(return_value=project.vm))
    monkeypatch.setattr(
        smoke,
        "inspect_project",
        Mock(side_effect=ToolError("Sandbox workspace/source mismatch")),
    )
    remove = Mock()
    monkeypatch.setattr(smoke, "run", remove)

    with pytest.raises(ToolError, match="workspace/source mismatch"):
        project.cleanup()

    remove.assert_not_called()
    assert project.record.is_file()
    assert project.scratch.is_dir()


def test_cleanup_keeps_existing_resources_when_name_was_never_reserved(
    project, monkeypatch
):
    prepare_failed_provisioning(project)
    project.reserved = False
    capture = Mock(return_value=project.vm)
    monkeypatch.setattr(smoke, "capture", capture)

    project.cleanup()

    capture.assert_not_called()
    assert project.record.is_file()
    assert project.record.with_suffix(".lock").is_file()
    assert not project.scratch.exists()
