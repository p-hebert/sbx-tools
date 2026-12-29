"""Host-controlled VM and T3 lifecycle; Linux guest helpers remain packaged."""

from __future__ import annotations

import gzip
import logging
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from ..core.process import confirm, private_dir, run
from ..core.validation import require, validate_sandbox_name
from . import sbx, t3

logger = logging.getLogger(__name__)


def create_vm(name, repo=None, refs=None):
    """Create a new Codex VM with only the requested clone/reference mounts.

    Does not start or provision T3. Callers must decide whether the name
    already exists and must never use this function to adopt an existing VM.
    """
    validate_sandbox_name(name)
    if repo:
        repo = Path(repo).expanduser().resolve(strict=True)
        require((repo / ".git").is_dir(), "Use a main Git staging checkout")
        run("git", "-C", repo, "rev-parse", "--verify", "HEAD")
        require(
            not run(
                "git", "-C", repo, "status", "--porcelain", capture_output=True
            ).stdout,
            "Staging is dirty",
        )

    # sbx options precede the agent and positional mounts
    mounts = [str(repo)] if repo else []
    if refs:
        require(repo is not None, "Optional read-only refs require a workspace")
        mounts.append(f"{Path(refs).expanduser().resolve(strict=True)}:/references:ro")

    sbx.invoke(
        "create",
        "--name",
        name,
        "--skills=off",
        "--static-mcp",
        "none",
        *(["--clone"] if repo else []),
        "codex",
        *mounts,
    )


def create(settings, name, repo=None, refs=None, profile=None, yes=False):
    """Create a VM, provision T3 and deploy committed config if available."""
    create_vm(name, repo, refs)
    t3.install_t3(settings, name, yes=yes)
    deploy_config(settings, name, profile, yes)


def deploy_config(settings, name, profile=None, yes=False):
    """Deploy committed configuration if configured, otherwise report how to add it."""
    if settings.config_root.is_dir():
        from .configuration import sync

        sync(settings, name, profile, yes=yes)
    else:
        logger.warning(
            "No ai-config checkout yet; run sbx-tools config init and config sync"
        )


def stop(settings, name, yes=False):
    """Stop active guest T3, snapshot selected conversation state, then stop the VM.

    The guest helper holds its lifecycle lock during streaming. Keep a partial
    host directory until gzip checksum and tar readability are verified. Only then
    rename to the final snapshot path and stop the sandbox. Retain partial data
    and leave the VM potentially running if any step fails.
    """
    validate_sandbox_name(name)
    sbx.existing(name)
    confirm("Finish agent turns and exit native CLI sessions; stop and back up?", yes)
    sbx.start(name)
    require(
        sbx.invoke(
            "exec",
            name,
            "test",
            "-x",
            "/home/agent/.local/bin/snapshot-state",
            check=False,
        ).returncode
        == 0,
        "Run sbx-tools t3 install first",
    )

    root = private_dir(private_dir(settings.state) / name)
    partial = Path(tempfile.mkdtemp(prefix=".partial.", dir=root))
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    final = root / f"{stamp}-{partial.name.rsplit('.', 1)[1]}"
    try:
        archive = partial / "state.tar.gz"
        with archive.open("xb") as stream:
            archive.chmod(0o600)
            sbx.invoke(
                "exec",
                "--no-progress",
                name,
                "/home/agent/.local/bin/snapshot-state",
                stdout=stream,
            )

        # Check full gzip stream (CRC included) and tar metadata, no extraction.
        with gzip.open(archive, "rb") as stream:
            while stream.read(1024 * 1024):
                pass

        with (
            tarfile.open(archive, "r:gz") as archive_file,
            (partial / "contents.txt").open("w") as contents_file,
        ):
            for member in archive_file:
                contents_file.write(repr(member.name) + "\n")

        (partial / "metadata.txt").write_text(f"sandbox={name}\nutc={stamp}\n")
        require(not final.exists(), "Snapshot path collision")
        partial.rename(final)
        logger.info("Verified archive: %s", final / "state.tar.gz")
        sbx.invoke("stop", name)
    except BaseException:
        logger.error(
            "Backup/stop incomplete. Check %s or %s; VM may remain running.",
            partial,
            final,
        )
        raise
