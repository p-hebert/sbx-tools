"""Seed the native T3 environment preference in a stopped Linux guest."""

import fcntl
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

MODE = "defaultThreadEnvMode"
REMOTE_BASE = "newWorktreesStartFromOrigin"


def unique_object(pairs):
    """Reject duplicate keys rather than silently discard existing values."""
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("duplicate object key")
    return values


def reject_constant(_value):
    """Reject non-JSON constants accepted by Python's decoder."""
    raise ValueError("invalid JSON constant")


def validate_native_settings(binary, contents):
    """Ask T3 to validate a private copy without opening the guest's database."""
    failure = "Cannot verify existing T3 settings with t3 doctor. Check T3 and retry."
    with tempfile.TemporaryDirectory(prefix="sbx-t3-settings-") as directory:
        copy = Path(directory) / "userdata/settings.json"
        copy.parent.mkdir()
        copy.write_bytes(contents)
        try:
            result = subprocess.run(
                [str(binary), "doctor", "--dry-run", "--base-dir", directory],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except subprocess.TimeoutExpired:
            raise SystemExit(failure) from None

    # In v0.1.18, doctor reports settings diagnostics before looking for a
    # database. This copy deliberately contains no database.
    if result.returncode != 1 or "DatabaseMissingError:" not in result.stderr:
        raise SystemExit(failure)
    if result.stdout.strip():
        raise ValueError("T3 reported a problem with the existing settings")


def read_settings(path, binary):
    """Read the native JSON object, treating an absent file as unset."""
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return {}

    if not stat.S_ISREG(metadata.st_mode):
        raise ValueError("expected a regular file")
    contents = path.read_bytes()
    settings = json.loads(
        contents.decode("utf-8"),
        object_pairs_hook=unique_object,
        parse_constant=reject_constant,
    )
    if not isinstance(settings, dict):
        raise TypeError("expected a JSON object")
    if settings.get(MODE) not in (None, "local", "worktree"):
        raise ValueError("defaultThreadEnvMode must be local, worktree or null")
    if REMOTE_BASE in settings and not isinstance(settings[REMOTE_BASE], bool):
        raise ValueError("newWorktreesStartFromOrigin must be a boolean")
    validate_native_settings(binary, contents)
    return settings


def seed_settings(path, binary):
    """Write an absent preference atomically and leave an existing one untouched."""
    try:
        settings = read_settings(path, binary)
        if MODE in settings:
            return f"Retained T3 workspace preference ({settings[MODE] or 'inherit'})."
        settings[MODE] = "worktree"
        # T3 v0.1.18 otherwise tries to fetch the base from its remote.
        settings.setdefault(REMOTE_BASE, False)
        payload = json.dumps(settings, indent=2, allow_nan=False) + "\n"
    except (ValueError, TypeError, RecursionError):
        raise SystemExit(
            f"Invalid T3 settings at {path}. Repair the configuration, "
            "then retry provisioning."
        ) from None

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".settings.", dir=path.parent)
    temporary = Path(name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)

    return "Saved T3 workspace preference (worktree)."


def configure():
    """Hold the managed startup lock and check for other guest T3 processes."""
    home = Path.home()
    lock = home / ".local/state/sbx-tools/t3.lock"
    lock.parent.mkdir(parents=True, exist_ok=True)
    with lock.open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit(
                "T3 is running or provisioning is in progress. Stop it or wait, then retry."
            ) from None

        status = subprocess.run(
            ["pgrep", "-u", str(os.geteuid()), "-x", "t3"],
            stdout=subprocess.DEVNULL,
            check=False,
        ).returncode
        if status == 0:
            raise SystemExit("T3 is running. Stop the guest T3 process and retry.")
        if status != 1:
            raise SystemExit(
                "Cannot determine whether T3 is running. Check pgrep and retry."
            )

        # start-t3 sets T3CODE_HOME to ~/.t3. T3 v0.1.18 reads user preferences
        # from userdata/settings.json under that home.
        return seed_settings(
            home / ".t3/userdata/settings.json", home / ".local/bin/t3"
        )


if __name__ == "__main__":
    previous_umask = os.umask(0o077)
    try:
        print(configure(), file=sys.stderr)
    except OSError as error:
        sys.exit(f"Cannot access T3 settings or lifecycle lock: {error.strerror}.")
    finally:
        os.umask(previous_umask)
