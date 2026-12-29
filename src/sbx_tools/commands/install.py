"""Explicit platform provisioning, not implicit authentication or policy changes."""

import logging
import platform
import shutil

from ..core.process import confirm, run
from ..core.validation import require

logger = logging.getLogger(__name__)


def install_sbx(dry_run=False, yes=False):
    """Install Docker's sbx CLI using Homebrew on a supported Apple Silicon Mac.

    An existing binary is retained. Dry run never alters the host. The caller must
    confirm trust and installation unless --yes was supplied; login remains manual.
    Pass Homebrew's -y option only on explicit --yes.
    """
    if shutil.which("sbx"):
        logger.info("sbx is already installed")
        if not dry_run:
            run("sbx", "version")

        return

    require(
        platform.system() == "Darwin" and platform.machine() == "arm64",
        "Automatic sbx installation currently targets Apple Silicon macOS; consult official docs for other platforms",
    )
    version = platform.mac_ver()[0]
    require(version and int(version.split(".")[0]) >= 14, "macOS 14+ required")
    require(
        shutil.which("brew"), "Install Homebrew first using its official instructions"
    )
    install_command = ["brew", "install"]
    if yes:
        install_command.append("-y")

    install_command.append("docker/tap/sbx")

    logger.info("brew trust docker/tap")
    logger.info("%s", " ".join(install_command))
    if dry_run:
        return

    confirm("Trust official Docker tap and install sbx?", yes)
    # Homebrew trust has no -y option. Its explicit invocation after our
    # confirmation grants trust; install accepts -y/--no-ask for dependencies.
    run("brew", "trust", "docker/tap")
    run(*install_command)
    logger.info("Verify sbx version; run sbx login yourself if needed.")


def configure_sbx(dry_run=False, yes=False):
    """Apply recommended host-wide sbx settings and restart its daemon.

    Disables SSH-agent forwarding and automatic host skills; enables the intended
    clone transport. Dry run lists changes. Existing active sandboxes can be affected.
    """
    settings = (
        ("ssh.agentForwardingEnabled", "false"),
        ("clone.originFromSource", "true"),
        ("clone.legacyTcpRemote", "false"),
        ("skills.defaultMode", "off"),
    )
    for key, value in settings:
        logger.info("sbx settings set %s %s", key, value)

    logger.info("sbx daemon restart")
    if dry_run:
        return

    confirm("These settings affect other sandboxes. Finish all tasks and apply?", yes)
    for key, value in settings:
        run("sbx", "settings", "set", key, value)

    run("sbx", "daemon", "restart")


def doctor(settings):
    """Report executable availability, configured roots and sbx settings without changing them."""
    logger.info("Platform: %s %s", platform.system(), platform.machine())
    for tool in ("sbx", "git", "ssh", "uv", "brew"):
        logger.info("%s: %s", tool, shutil.which(tool) or "(not found)")

    logger.info(
        "Settings: %s (%s)",
        settings.file,
        "present" if settings.file.exists() else "defaults",
    )
    logger.info("AI config: %s", settings.config_root)
    logger.info("State: %s", settings.state)
    logger.info("Reviews: %s", settings.reviews)
    if shutil.which("sbx"):
        run("sbx", "version", check=False)
        run("sbx", "settings", "ls", check=False)

    logger.warning(
        "Inspect actual project mounts, credential scopes and network policies separately."
    )
