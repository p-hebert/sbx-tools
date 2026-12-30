"""Exercise real snapshot validation and publication against a simulated sbx CLI."""

import gzip
import io
import stat
import subprocess
import tarfile
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from sbx_tools.services import lifecycle


@pytest.fixture
def settings(tmp_path):
    return SimpleNamespace(state=tmp_path / "state")


@pytest.fixture
def archive():
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as stream:
        data = b"synthetic state"
        member = tarfile.TarInfo("state/example.txt")
        member.size = len(data)
        stream.addfile(member, io.BytesIO(data))
    return buffer.getvalue()


@pytest.fixture
def sandbox(settings):
    """Simulate sbx and record published paths at shutdown."""
    fake = SimpleNamespace(payload=b"", transfer_error=False, stopped_with=[])

    def invoke(*args, **kwargs):
        if args[:2] == ("exec", "--no-progress"):
            kwargs["stdout"].write(fake.payload)
            if fake.transfer_error:
                raise subprocess.CalledProcessError(23, args)
        elif args[0] == "stop":
            fake.stopped_with.append(list((settings.state / args[1]).iterdir()))
        elif args[0] not in {"inspect", "run"} and args[:3] != ("exec", "demo", "test"):
            pytest.fail(f"Unexpected sbx operation: {args[0]}")
        return subprocess.CompletedProcess(args, 0)

    with patch.object(
        lifecycle.sbx, "invoke", autospec=True, side_effect=invoke
    ) as command:
        fake.command = command
        yield fake


def test_stop_publishes_before_shutdown_when_archive_is_valid(
    settings, archive, sandbox
):
    sandbox.payload = archive
    lifecycle.stop(settings, "demo", yes=True)

    (snapshot,) = (settings.state / "demo").iterdir()
    assert not snapshot.name.startswith(".")
    assert sandbox.stopped_with == [[snapshot]]
    assert sandbox.command.call_args.args == ("stop", "demo")
    saved = snapshot / "state.tar.gz"
    assert saved.read_bytes() == archive
    assert stat.S_IMODE(saved.stat().st_mode) == 0o600
    assert stat.S_IMODE(snapshot.stat().st_mode) == 0o700
    assert (snapshot / "contents.txt").read_text() == "'state/example.txt'\n"
    assert (snapshot / "metadata.txt").read_text().splitlines()[0] == "sandbox=demo"
    assert not (snapshot / "state").exists()


@pytest.mark.parametrize(
    ("payload", "transfer_error", "error", "reason"),
    [
        (b"interrupted", True, subprocess.CalledProcessError, "exit status 23"),
        (b"invalid gzip", False, gzip.BadGzipFile, "Not a gzipped file"),
        (gzip.compress(b"invalid tar"), False, tarfile.ReadError, "truncated header"),
    ],
    ids=["transfer-failed", "bad-gzip", "bad-tar"],
)
def test_stop_retains_partial_without_shutdown_when_backup_fails(
    settings, sandbox, payload, transfer_error, error, reason
):
    sandbox.payload = payload
    sandbox.transfer_error = transfer_error

    with pytest.raises(error, match=reason):
        lifecycle.stop(settings, "demo", yes=True)

    (partial,) = (settings.state / "demo").iterdir()
    assert partial.name.startswith(".partial.")
    assert (partial / "state.tar.gz").read_bytes() == payload
    assert not (partial / "metadata.txt").exists()
    assert sandbox.stopped_with == []
    assert all(call.args[0] != "stop" for call in sandbox.command.call_args_list)
