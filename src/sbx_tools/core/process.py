"""Checked, argument-vector subprocess execution; no host shell interpolation."""

from __future__ import annotations

import logging
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

from .validation import Cancelled, require

logger = logging.getLogger(__name__)


def run(*args, check=True, **kw):
    """Execute an argument vector without an implicit host shell; fail on nonzero exit by default.

    Callers may pipe input/output or opt out of check for expected return codes.
    Do not add command logging here: arguments may contain private payloads.
    """
    return subprocess.run([os.fspath(a) for a in args], check=check, **kw)


def capture(*args, **kw):
    """Run a command and return its trimmed textual stdout."""
    return run(*args, stdout=subprocess.PIPE, text=True, **kw).stdout.strip()


def confirm(message, yes=False):
    """Ask for explicit approval, reprompt on invalid input, and fail closed.

    Enter, n/no and EOF cancel; --yes is only used by callers that permit
    bypassing routine confirmation. Ctrl+C propagates to the CLI boundary.
    """
    if yes:
        return

    while True:
        try:
            answer = input(message + " [y/N] ").strip().lower()
        except EOFError:
            raise Cancelled("Cancelled (no input)") from None

        if answer in ("y", "yes"):
            return

        if answer in ("", "n", "no"):
            raise Cancelled("Cancelled")

        logger.warning("Please enter y/yes or n/no (default: no).")


def private_dir(path: Path):
    """Create or verify a private directory, refuse a direct symlink and enforce mode 0700."""
    require(not path.is_symlink(), f"Refusing symlinked directory: {path}")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(path.is_dir(), f"Not a directory: {path}")
    path.chmod(0o700)
    return path


@contextmanager
def stream_stdout(*args):
    """Yield a checked command's binary stdout without buffering it in memory.

    Drain trailing bytes on success and check the process exit status. If the
    consumer rejects its output, terminate the producer rather than waiting on
    a full pipe. Stderr remains attached to the caller.
    """
    command = [os.fspath(argument) for argument in args]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as process:
        try:
            yield process.stdout
            while process.stdout.read(64 * 1024):
                pass

            status = process.wait()
            if status:
                raise subprocess.CalledProcessError(status, command)

        except BaseException:
            if process.poll() is None:
                process.kill()

            process.wait()
            raise
