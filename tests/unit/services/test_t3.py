"""Guest provisioning and SSH tests with no guest, policy changes or network."""

import errno
import fcntl
import json
import os
import runpy
import subprocess
import sys
from pathlib import Path
from stat import S_IMODE
from types import SimpleNamespace
from unittest.mock import call, patch

import pytest

from sbx_tools.core.validation import Cancelled, ToolError
from sbx_tools.services import git, lifecycle, t3

T3 = "/home/agent/.local/bin/t3"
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
    if args[-2:] == (T3, "--version"):
        return subprocess.CompletedProcess(args, 0, stdout="t3 v0.1.18\n")
    if args[-3:] == (T3, "policy", "settings"):
        return subprocess.CompletedProcess(
            args,
            0,
            stdout="defaultThreadEnvMode = (no default)\nnewWorktreesStartFromOrigin = true\n",
        )
    if args[:2] == ("policy", "check"):
        status = "Allowed:" if args[-1] == "github.com" else "Denied:"
        return subprocess.CompletedProcess(args, 0, stdout=status + " existing policy")
    return subprocess.CompletedProcess(args, 0)


def test_install_deploys_helpers_without_reinstalling_existing_binary(settings, guest):
    def installed(*args, **kwargs):
        if args[:3] == ("exec", "box", "test"):
            return subprocess.CompletedProcess(args, 0)
        return installer_response(*args, **kwargs)

    guest.side_effect = installed
    t3.install_t3(settings, "box")
    assert not any(c.args[0] == "policy" for c in guest.call_args_list)
    commands = [
        c
        for c in guest.call_args_list
        if c.args[:5] == ("exec", "-i", "box", "bash", "-c")
    ]
    for command, helper in zip(
        commands, ["start-t3", "stop-t3", "snapshot-state"], strict=True
    ):
        assert command.args[-2:] == ("bash", helper)
        assert command.kwargs["input"] == (t3.GUEST / helper).read_bytes()


@pytest.fixture
def guest_state(guest, tmp_path):
    """Use temporary guest files and execute the transmitted Python payload."""
    home = tmp_path / "guest"
    home.mkdir()
    state = SimpleNamespace(
        settings=home / ".t3/userdata/settings.json",
        lock=home / ".local/state/sbx-tools/t3.lock",
        installed=True,
        version="t3 v0.1.18\n",
        setting_supported=True,
        pgrep_status=1,
        doctor_stdout="",
        doctor_stderr="DatabaseMissingError: No existing T3 Code database was found in this data directory.",
        doctor_timeout=False,
    )

    def guest_process(command, **kwargs):
        if command == ["pgrep", "-u", str(os.geteuid()), "-x", "t3"]:
            assert kwargs == {"stdout": subprocess.DEVNULL, "check": False}
            return subprocess.CompletedProcess(command, state.pgrep_status)

        binary, doctor, dry_run, base_dir, directory = command
        assert (binary, doctor, dry_run, base_dir) == (
            str(home / ".local/bin/t3"),
            "doctor",
            "--dry-run",
            "--base-dir",
        )
        copy = Path(directory) / "userdata/settings.json"
        assert copy.read_bytes() == state.settings.read_bytes()
        assert S_IMODE(copy.stat().st_mode) == 0o600
        if state.doctor_timeout:
            raise subprocess.TimeoutExpired(command, kwargs["timeout"])
        return subprocess.CompletedProcess(
            command, 1, stdout=state.doctor_stdout, stderr=state.doctor_stderr
        )

    def respond(*args, **kwargs):
        if args[:3] == ("exec", "box", "test"):
            return subprocess.CompletedProcess(args, 0 if state.installed else 1)
        if args[-2:] == ("sh", INSTALLER):
            state.installed = True
        if args[-2:] == (T3, "--version"):
            return subprocess.CompletedProcess(args, 0, stdout=state.version)
        if args[-3:] == (T3, "policy", "settings") and not state.setting_supported:
            return subprocess.CompletedProcess(args, 0, stdout='environmentName = ""')
        if args == ("exec", "-i", "box", "python3", "-"):
            script = t3.GUEST / "configure-t3.py"
            assert kwargs["input"] == script.read_bytes()
            with (
                patch.object(Path, "home", return_value=home),
                patch.object(
                    subprocess,
                    "run",
                    autospec=True,
                    side_effect=guest_process,
                ),
            ):
                try:
                    runpy.run_path(str(script), run_name="__main__")
                except SystemExit as exc:
                    if isinstance(exc.code, str):
                        print(exc.code, file=sys.stderr)
                        return subprocess.CompletedProcess(args, 1)
                    return subprocess.CompletedProcess(args, exc.code or 0)
            return subprocess.CompletedProcess(args, 0)
        return installer_response(*args, **kwargs)

    guest.side_effect = respond
    return state


def test_install_seeds_the_native_default_when_t3_is_fresh(
    settings, guest, guest_state
):
    guest_state.installed = False
    with patch("builtins.input", side_effect=["yes", "yes"]):
        t3.install_t3(settings, "box")

    assert json.loads(guest_state.settings.read_text()) == {
        "defaultThreadEnvMode": "worktree",
        "newWorktreesStartFromOrigin": False,
    }
    assert S_IMODE(guest_state.settings.stat().st_mode) == 0o600
    assert any(
        c.args == ("exec", "-e", "T3CODE_VERSION=0.1.18", "box", "sh", INSTALLER)
        for c in guest.call_args_list
    )
    for probe in (("--version",), ("policy", "settings")):
        assert (
            call(
                "exec",
                "--no-progress",
                "box",
                T3,
                *probe,
                capture_output=True,
                text=True,
                check=False,
            )
            in guest.call_args_list
        )


def test_install_preserves_unrelated_settings_and_leaves_seeded_file_on_repeat(
    settings, guest_state
):
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    previous = {
        "environmentName": "Example",
        "projectSettingsOverrides": {"p": {"defaultThreadEnvMode": "local"}},
    }
    path.write_text(json.dumps(previous))

    t3.install_t3(settings, "box")
    assert json.loads(path.read_text()) == {
        **previous,
        "defaultThreadEnvMode": "worktree",
        "newWorktreesStartFromOrigin": False,
    }
    seeded = path.stat()
    t3.install_t3(settings, "box")
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (
        seeded.st_ino,
        seeded.st_mtime_ns,
    )


def test_install_retains_explicit_start_from_remote_preference(settings, guest_state):
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    path.write_text('{"newWorktreesStartFromOrigin":true}')

    t3.install_t3(settings, "box")
    assert json.loads(path.read_text()) == {
        "defaultThreadEnvMode": "worktree",
        "newWorktreesStartFromOrigin": True,
    }


@pytest.mark.parametrize("mode", ["local", "worktree", None])
def test_install_retains_explicit_workspace_preference(settings, guest_state, mode):
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    prior = json.dumps({"defaultThreadEnvMode": mode, "environmentName": "Example"})
    path.write_text(prior)
    original = path.stat()

    t3.install_t3(settings, "box")
    assert path.read_text() == prior
    assert (path.stat().st_ino, path.stat().st_mtime_ns) == (
        original.st_ino,
        original.st_mtime_ns,
    )


@pytest.mark.parametrize(
    "prior",
    [
        '{"broken":',
        "[]",
        '{"defaultThreadEnvMode":"unknown"}',
        '{"newWorktreesStartFromOrigin":"yes"}',
        '{"a":NaN}',
        '{"a":1,"a":2}',
        "\xff",
    ],
    ids=[
        "malformed",
        "array",
        "invalid-mode",
        "invalid-worktree-base",
        "non-json-number",
        "duplicate",
        "encoding",
    ],
)
def test_install_refuses_invalid_settings_without_overwriting(
    settings, guest_state, prior, capsys, caplog
):
    caplog.set_level("INFO", logger=t3.__name__)
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    path.write_bytes(prior.encode("latin1"))

    with pytest.raises(ToolError, match="Unable to configure T3"):
        t3.install_t3(settings, "box")
    assert "Invalid T3 settings" in capsys.readouterr().err
    assert path.read_bytes() == prior.encode("latin1")
    assert "T3 ready" not in caplog.text


def test_install_refuses_settings_symlink_without_changing_its_target(
    settings, guest_state, capsys, tmp_path
):
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    target = tmp_path / "unrelated.json"
    target.write_text('{"environmentName":"Example"}')
    path.symlink_to(target)

    with pytest.raises(ToolError, match="Unable to configure T3"):
        t3.install_t3(settings, "box")
    assert "Invalid T3 settings" in capsys.readouterr().err
    assert path.is_symlink()
    assert target.read_text() == '{"environmentName":"Example"}'


@pytest.mark.parametrize(
    ("stdout", "stderr", "timeout", "diagnostic"),
    [
        ("Settings file rejected: <private path>", None, False, "Invalid T3 settings"),
        ("", "Unknown command doctor", False, "Cannot verify existing T3 settings"),
        ("", None, True, "Cannot verify existing T3 settings"),
    ],
    ids=[
        "native-schema-rejection",
        "unavailable-native-validation",
        "validation-timeout",
    ],
)
def test_install_refuses_to_rewrite_settings_when_native_validation_fails(
    settings, guest_state, capsys, stdout, stderr, timeout, diagnostic
):
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    prior = '{"environmentName":"Example"}' if not stdout else '{"environmentName":42}'
    path.write_text(prior)
    guest_state.doctor_stdout = stdout
    guest_state.doctor_timeout = timeout
    if stderr:
        guest_state.doctor_stderr = stderr

    with pytest.raises(ToolError, match="Unable to configure T3"):
        t3.install_t3(settings, "box")
    stderr = capsys.readouterr().err
    assert diagnostic in stderr
    assert "<private path>" not in stderr
    assert path.read_text() == prior


@pytest.mark.parametrize(
    ("version", "supported"),
    [("t3 v0.1.17\n", True), ("t3 v0.1.18\n", False), ("unknown format", True)],
    ids=["older", "schema-missing", "unrecognized"],
)
def test_install_refuses_unverified_t3_without_writing_settings(
    settings, guest, guest_state, version, supported
):
    guest_state.version = version
    guest_state.setting_supported = supported

    with pytest.raises(ToolError, match=r"Install T3 0\.1\.18 or later"):
        t3.install_t3(settings, "box")
    assert not guest_state.settings.exists()
    assert not any("-i" in c.args for c in guest.call_args_list)


@pytest.mark.parametrize("reason", ["write error", "interruption"])
def test_install_safely_retries_if_settings_publication_fails(
    settings, guest_state, capsys, caplog, reason
):
    caplog.set_level("INFO", logger=t3.__name__)
    path = guest_state.settings
    path.parent.mkdir(parents=True)
    prior = '{"environmentName":"Example"}'
    path.write_text(prior)
    error = (
        OSError(errno.ENOSPC, "No space left")
        if reason == "write error"
        else KeyboardInterrupt()
    )
    expected = ToolError if reason == "write error" else KeyboardInterrupt

    with patch.object(os, "replace", side_effect=error), pytest.raises(expected):
        t3.install_t3(settings, "box")
    if reason == "write error":
        assert "No space left" in capsys.readouterr().err
    assert "T3 ready" not in caplog.text
    assert path.read_text() == prior
    assert list(path.parent.iterdir()) == [path]

    t3.install_t3(settings, "box")
    assert json.loads(path.read_text()) == {
        "environmentName": "Example",
        "defaultThreadEnvMode": "worktree",
        "newWorktreesStartFromOrigin": False,
    }


def test_project_init_retries_t3_configuration_and_preserves_non_default_base(
    settings, guest_state, source, local_git, tmp_path
):
    local_git(source, "branch", "-m", "release/stable")
    base = local_git(source, "rev-parse", "HEAD")
    settings.args.repo = str(source)
    settings.args.sandbox = "box"
    record = settings.records / "app.json"
    stage = tmp_path / "ai-workspace/app"
    capture = git.capture
    listings = iter(["", "box", "box"])
    replace = os.replace

    def capture_with_vm_listing(*args, **kwargs):
        if args == ("sbx", "ls", "-q"):
            return next(listings)
        return capture(*args, **kwargs)

    def fail_guest_replace(source, target):
        if Path(target) == guest_state.settings:
            raise OSError(errno.ENOSPC, "No space left")
        return replace(source, target)

    with (
        patch.object(
            git, "capture", side_effect=capture_with_vm_listing, autospec=True
        ),
        patch.object(lifecycle, "create_vm", autospec=True) as create,
        patch.object(t3.sbx, "inspect_project", autospec=True, return_value="vm-id"),
    ):
        with (
            patch.object(os, "replace", side_effect=fail_guest_replace),
            pytest.raises(ToolError, match="Unable to configure T3"),
        ):
            git.init(settings, "app", yes=True)
        assert json.loads(record.read_text())["phase"] == "sandbox_ready"
        assert not guest_state.settings.exists()

        git.init(settings, "app", yes=True)
        assert json.loads(record.read_text())["phase"] == "complete"
        assert json.loads(guest_state.settings.read_text()) == {
            "defaultThreadEnvMode": "worktree",
            "newWorktreesStartFromOrigin": False,
        }
        previous = guest_state.settings.stat()
        git.init(settings, "app", yes=True)
        assert guest_state.settings.stat().st_mtime_ns == previous.st_mtime_ns
    create.assert_called_once_with("box", stage, None)
    for checkout in (source, stage):
        assert local_git(checkout, "branch", "--show-current") == "release/stable"
        assert local_git(checkout, "rev-parse", "HEAD") == base
        assert local_git(checkout, "status", "--porcelain") == ""
        assert not (checkout / "t3.json").exists()


@pytest.mark.parametrize("condition", ["managed", "unmanaged", "indeterminate"])
def test_install_refuses_to_write_when_t3_may_be_using_settings(
    settings, guest_state, capsys, condition
):
    guest_state.lock.parent.mkdir(parents=True)
    with guest_state.lock.open("w") as lock:
        if condition == "managed":
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        else:
            guest_state.pgrep_status = 0 if condition == "unmanaged" else 2
        with pytest.raises(ToolError, match="Unable to configure T3"):
            t3.install_t3(settings, "box")
    assert not guest_state.settings.exists()
    expected = "Cannot determine" if condition == "indeterminate" else "T3 is running"
    assert expected in capsys.readouterr().err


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
