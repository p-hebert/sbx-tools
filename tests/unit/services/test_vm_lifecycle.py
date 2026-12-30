"""Check the VM creation boundary and sequencing of provisioning."""

import subprocess
import tarfile
from unittest.mock import Mock, call, patch

import pytest

from sbx_tools.core.validation import Cancelled, ToolError
from sbx_tools.services import configuration, lifecycle


def test_create_vm_confines_mounts_when_staging_and_references_are_requested(
    source, tmp_path
):
    refs = tmp_path / "references"
    refs.mkdir()
    with patch.object(lifecycle.sbx, "invoke", autospec=True) as invoke:
        lifecycle.create_vm("box", source, refs)
    invoke.assert_called_once_with(
        "create",
        "--name",
        "box",
        "--skills=off",
        "--static-mcp",
        "none",
        "--clone",
        "codex",
        str(source.resolve()),
        f"{refs.resolve()}:/references:ro",
    )


def test_create_vm_refuses_dirty_checkout_when_source_modified(source):
    (source / "file").write_text("local changes")
    with (
        patch.object(lifecycle.sbx, "invoke", autospec=True) as invoke,
        pytest.raises(ToolError, match="^Staging is dirty$"),
    ):
        lifecycle.create_vm("box", source)
    invoke.assert_not_called()
    assert (source / "file").read_text() == "local changes"


def test_create_vm_refuses_references_when_workspace_absent(tmp_path):
    with (
        patch.object(lifecycle.sbx, "invoke", autospec=True) as invoke,
        pytest.raises(ToolError, match="require a workspace"),
    ):
        lifecycle.create_vm("box", refs=tmp_path)
    invoke.assert_not_called()


@pytest.mark.parametrize("has_config", [True, False])
def test_create_provisions_in_order_when_no_mounts_requested(
    settings, has_config, caplog
):
    if has_config:
        settings.config_root.mkdir()
    order = Mock()
    with (
        patch.object(lifecycle.sbx, "invoke", autospec=True) as invoke,
        patch.object(lifecycle.t3, "install_t3", autospec=True) as install,
        patch.object(configuration, "sync", autospec=True) as sync,
    ):
        order.attach_mock(invoke, "create")
        order.attach_mock(install, "install")
        order.attach_mock(sync, "sync")
        lifecycle.create(settings, "box", profile="work", yes=True)
    expected = [
        call.create(
            "create", "--name", "box", "--skills=off", "--static-mcp", "none", "codex"
        ),
        call.install(settings, "box", yes=True),
    ]
    if has_config:
        expected.append(call.sync(settings, "box", "work", yes=True))
    else:
        assert "No ai-config checkout" in caplog.text
    assert order.mock_calls == expected


def test_stop_avoids_start_and_snapshot_when_user_refuses(settings):
    with (
        patch.object(lifecycle.sbx, "invoke", autospec=True) as invoke,
        patch("builtins.input", return_value="no"),
        pytest.raises(Cancelled, match="^Cancelled$"),
    ):
        lifecycle.stop(settings, "box")
    assert [c.args for c in invoke.call_args_list] == [("inspect", "box")]
    assert not settings.state.exists()


def test_stop_retains_verified_snapshot_when_shutdown_fails(settings):
    def invoke(*args, **kwargs):
        if args[:2] == ("exec", "--no-progress"):
            with tarfile.open(fileobj=kwargs["stdout"], mode="w:gz") as archive:
                archive.addfile(tarfile.TarInfo("state/example"))
        if args[0] == "stop":
            raise subprocess.CalledProcessError(12, args)
        return subprocess.CompletedProcess(args, 0)

    with (
        patch.object(lifecycle.sbx, "invoke", autospec=True, side_effect=invoke),
        pytest.raises(subprocess.CalledProcessError, match="exit status 12") as error,
    ):
        lifecycle.stop(settings, "box", yes=True)

    assert error.value.cmd == ("stop", "box")
    (snapshot,) = (settings.state / "box").iterdir()
    assert not snapshot.name.startswith(".partial.")
    assert (snapshot / "contents.txt").read_text() == "'state/example'\n"
    with tarfile.open(snapshot / "state.tar.gz") as archive:
        assert archive.getnames() == ["state/example"]
