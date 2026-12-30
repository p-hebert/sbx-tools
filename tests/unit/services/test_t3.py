"""Guest provisioning and SSH tests with no guest, policy changes or network."""

import subprocess
from unittest.mock import call, patch

import pytest

from sbx_tools.core.validation import Cancelled, ToolError
from sbx_tools.services import t3

INSTALLER = "/home/agent/.local/state/sbx-tools/t3-install.sh"
# The simulated sandbox already allows github.com.
TEMPORARY = ["t3.codes", "api.github.com", "release-assets.githubusercontent.com"]


@pytest.fixture
def guest():
    with patch.object(t3.sbx, "invoke", autospec=True) as invoke:
        yield invoke


def installer_response(*args, **kwargs):
    if args[:3] == ("exec", "box", "test"):
        return subprocess.CompletedProcess(args, 1)
    if args[:2] == ("policy", "check"):
        status = "Allowed:" if args[-1] == "github.com" else "Denied:"
        return subprocess.CompletedProcess(args, 0, stdout=status + " existing policy")
    return subprocess.CompletedProcess(args, 0)


def test_install_deploys_only_helpers_when_binary_exists(settings, guest):
    guest.return_value.returncode = 0
    t3.install_t3(settings, "box")
    commands = guest.call_args_list
    assert [c.args[0] for c in commands] == [
        "inspect",
        "run",
        "exec",
        "exec",
        "exec",
        "exec",
        "exec",
        "exec",
        "exec",
    ]
    assert commands[5].args == ("exec", "box", "/home/agent/.local/bin/t3", "--version")
    for command, helper in zip(
        commands[6:], ["start-t3", "stop-t3", "snapshot-state"], strict=True
    ):
        assert command.args[:5] == ("exec", "-i", "box", "bash", "-c")
        assert command.args[-2:] == ("bash", helper)
        assert command.kwargs["input"] == (t3.GUEST / helper).read_bytes()


@pytest.mark.parametrize(
    ("probe", "reason"),
    [(1, "Stop existing T3 first"), (2, "Unable to check existing T3")],
    ids=["busy", "indeterminate"],
)
def test_install_stops_before_policy_changes_when_preflight_fails(
    settings, guest, probe, reason
):
    def preflight(*args, **kwargs):
        failed = args[:3] == ("exec", "box", "python3" if probe == 1 else "test")
        return subprocess.CompletedProcess(args, probe if failed else 0)

    guest.side_effect = preflight
    with pytest.raises(ToolError, match=reason):
        t3.install_t3(settings, "box", yes=True)
    assert all(c.args[0] != "policy" for c in guest.call_args_list)
    assert guest.call_args.args[2] == ("python3" if probe == 1 else "test")


def test_install_requires_both_consents_and_revokes_only_own_rules_when_approved(
    settings, guest
):
    guest.side_effect = installer_response
    with patch("builtins.input", side_effect=["yes", "yes"]) as prompt:
        t3.install_t3(settings, "box", yes=True, version="1.2.3")
    assert prompt.call_count == 2
    commands = [c.args for c in guest.call_args_list]
    assert [a for a in commands if a[:2] == ("policy", "allow")] == [
        ("policy", "allow", "network", "--sandbox", "box", host) for host in TEMPORARY
    ]
    display = commands.index(("exec", "box", "cat", INSTALLER))
    execute = commands.index(
        ("exec", "-e", "T3CODE_VERSION=1.2.3", "box", "sh", INSTALLER)
    )
    assert display < execute
    assert [a for a in commands if a[:2] == ("policy", "rm")] == [
        ("policy", "rm", "network", "--sandbox", "box", "--resource", host, "--force")
        for host in TEMPORARY
    ]
    assert commands[execute + 1][:2] == ("policy", "rm")


@pytest.mark.parametrize(
    "answers",
    [["no"], ["yes", "no"], ["yes", EOFError()]],
    ids=["policy", "execution", "eof"],
)
def test_install_never_executes_when_consent_missing_even_with_yes(
    settings, guest, answers
):
    guest.side_effect = installer_response
    with (
        patch("builtins.input", side_effect=answers),
        pytest.raises(Cancelled, match="^Cancelled"),
    ):
        t3.install_t3(settings, "box", yes=True)
    commands = [c.args for c in guest.call_args_list]
    assert not any("sh" in a or "-i" in a for a in commands)
    if len(answers) == 1:
        assert all(a[0] != "policy" for a in commands)
    else:
        assert ("exec", "box", "cat", INSTALLER) in commands
        assert [a[-2] for a in commands if a[:2] == ("policy", "rm")] == TEMPORARY


@pytest.mark.parametrize("failure", ["unknown-policy", "installer", "cleanup"])
def test_install_cleans_up_prior_grants_when_a_step_fails(settings, guest, failure):
    def respond(*args, **kwargs):
        if (
            failure == "unknown-policy"
            and args[:2] == ("policy", "check")
            and args[-1] == "api.github.com"
        ):
            return subprocess.CompletedProcess(args, 1, stdout="unknown")
        if failure == "installer" and args[-2:] == ("sh", INSTALLER):
            raise subprocess.CalledProcessError(19, args)
        if (
            failure == "cleanup"
            and args[:2] == ("policy", "rm")
            and args[-2] == "t3.codes"
        ):
            return subprocess.CompletedProcess(args, 1)
        return installer_response(*args, **kwargs)

    guest.side_effect = respond
    reason = {
        "unknown-policy": "Unrecognized policy check result",
        "installer": "exit status 19",
        "cleanup": "Could not revoke temporary rules; inspect manually: t3.codes",
    }[failure]
    error = subprocess.CalledProcessError if failure == "installer" else ToolError
    with (
        patch("builtins.input", return_value="yes"),
        pytest.raises(error, match=reason),
    ):
        t3.install_t3(settings, "box")
    commands = [c.args for c in guest.call_args_list]
    expected = TEMPORARY[:1] if failure == "unknown-policy" else TEMPORARY
    assert [a[-2] for a in commands if a[:2] == ("policy", "rm")] == expected
    assert not any("-i" in a for a in commands)
    if failure == "unknown-policy":
        assert all(INSTALLER not in a for a in commands)


@pytest.mark.parametrize("port", [1024, 65535])
def test_start_uses_loopback_without_agent_forwarding_when_port_valid(guest, port):
    guest.return_value.returncode = 0
    with patch.object(t3, "run", autospec=True) as ssh:
        t3.start_t3("box", port)
    ssh.assert_called_once_with(
        "/usr/bin/ssh",
        "-a",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-L",
        f"127.0.0.1:{port}:127.0.0.1:3773",
        "box.sbx",
        "exec /home/agent/.local/bin/start-t3",
    )


@pytest.mark.parametrize("port", [1023, 65536])
def test_start_refuses_before_guest_access_when_port_invalid(guest, port):
    with (
        patch.object(t3, "run", autospec=True) as ssh,
        pytest.raises(ToolError, match="Host port must be"),
    ):
        t3.start_t3("box", port)
    guest.assert_not_called()
    ssh.assert_not_called()


def test_stop_runs_only_managed_helper_when_approved(guest):
    guest.return_value.returncode = 0
    t3.stop_t3("box", yes=True)
    assert guest.call_args_list == [
        call("inspect", "box", stdout=subprocess.DEVNULL),
        call(
            "exec", "box", "test", "-x", "/home/agent/.local/bin/stop-t3", check=False
        ),
        call("exec", "box", "/home/agent/.local/bin/stop-t3"),
    ]


def test_stop_leaves_vm_untouched_when_helper_missing(guest):
    guest.return_value.returncode = 1
    with pytest.raises(ToolError, match="stop helper unavailable"):
        t3.stop_t3("box", yes=True)
    assert [c.args[0] for c in guest.call_args_list] == ["inspect", "exec"]
    assert guest.call_args.args[2:4] == ("test", "-x")
