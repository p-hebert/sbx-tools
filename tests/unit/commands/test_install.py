"""Exercise setup decisions without installing software or changing policy."""

from unittest.mock import call, patch

import pytest

from sbx_tools import cli
from sbx_tools.commands import install
from sbx_tools.core.validation import Cancelled, ToolError


@pytest.fixture
def mac():
    with (
        patch.object(install, "platform", autospec=True) as platform,
        patch.object(
            install.shutil, "which", side_effect={"brew": "/bin/brew"}.get
        ) as which,
        patch.object(install, "run", autospec=True) as run,
    ):
        platform.system.return_value = "Darwin"
        platform.machine.return_value = "arm64"
        platform.mac_ver.return_value = ("14.0", "", "")
        yield platform, which, run


@pytest.mark.parametrize("dry_run", [True, False])
def test_install_retains_binary_when_already_present(mac, dry_run):
    _, which, run = mac
    which.side_effect = {"sbx": "/bin/sbx"}.get
    install.install_sbx(dry_run=dry_run)
    assert run.call_args_list == ([] if dry_run else [call("sbx", "version")])


@pytest.mark.parametrize(
    ("system", "machine", "version", "brew", "reason"),
    [
        ("Linux", "arm64", "14", True, "Apple Silicon"),
        ("Darwin", "x86_64", "14", True, "Apple Silicon"),
        ("Darwin", "arm64", "13.6", True, "macOS 14"),
        ("Darwin", "arm64", "14", False, "Install Homebrew first"),
    ],
    ids=["linux", "intel", "old-release", "missing-brew"],
)
def test_install_does_nothing_when_prerequisite_missing(
    mac, system, machine, version, brew, reason
):
    platform, which, run = mac
    platform.system.return_value = system
    platform.machine.return_value = machine
    platform.mac_ver.return_value = (version, "", "")
    if not brew:
        which.side_effect = None
        which.return_value = None
    with pytest.raises(ToolError, match=reason):
        install.install_sbx(yes=True)
    run.assert_not_called()


@pytest.mark.parametrize("yes", [True, False])
def test_brew_install_uses_dependency_flag_only_when_requested(mac, yes):
    _, _, run = mac
    with patch("builtins.input", return_value="yes") as prompt:
        install.install_sbx(yes=yes)
    assert prompt.call_count == (0 if yes else 1)
    install_args = (
        ["brew", "install", "-y", "docker/tap/sbx"]
        if yes
        else ["brew", "install", "docker/tap/sbx"]
    )
    assert run.call_args_list == [
        call("brew", "trust", "docker/tap"),
        call(*install_args),
    ]


@pytest.mark.parametrize("operation", [install.install_sbx, install.configure_sbx])
def test_setup_avoids_side_effects_when_previewed_or_refused(mac, operation, caplog):
    _, _, run = mac
    caplog.set_level("INFO")
    with patch("builtins.input", return_value="no") as prompt:
        operation(dry_run=True)
        prompt.assert_not_called()
        expected = (
            "brew install docker/tap/sbx"
            if operation is install.install_sbx
            else "sbx daemon restart"
        )
        assert caplog.messages[-1] == expected
        with pytest.raises(Cancelled, match="^Cancelled$"):
            operation()
    prompt.assert_called_once()
    run.assert_not_called()


def test_configure_restarts_after_restricting_settings_when_approved(mac):
    _, _, run = mac
    install.configure_sbx(yes=True)
    assert run.call_args_list == [
        call("sbx", "settings", "set", "ssh.agentForwardingEnabled", "false"),
        call("sbx", "settings", "set", "clone.originFromSource", "true"),
        call("sbx", "settings", "set", "clone.legacyTcpRemote", "false"),
        call("sbx", "settings", "set", "skills.defaultMode", "off"),
        call("sbx", "daemon", "restart"),
    ]


@pytest.mark.parametrize("present", [True, False])
def test_doctor_reports_availability_without_writes_when_run(
    mac, settings, caplog, present
):
    _, which, run = mac
    caplog.set_level("INFO")
    if present:
        which.side_effect = {"sbx": "/bin/sbx"}.get
        settings.file.write_text("[paths]")
    assert (
        cli.main(
            ["--settings-file", str(settings.file), "doctor"] if present else ["doctor"]
        )
        == 0
    )
    assert ("sbx: /bin/sbx" if present else "sbx: (not found)") in caplog.messages
    assert f"State: {settings.state}" in caplog.messages
    assert run.call_args_list == (
        [
            call("sbx", "version", check=False),
            call("sbx", "settings", "ls", check=False),
        ]
        if present
        else []
    )
    assert not settings.state.exists()
