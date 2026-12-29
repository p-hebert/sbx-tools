"""sbx-tools command line; all external execution delegated to services."""

from __future__ import annotations

import argparse
import logging
import os
import subprocess
import tarfile

from . import __version__
from .commands import config, install, project, review, sandbox, t3
from .commands import settings as settings_command
from .core.logging_config import configure_logging
from .core.settings import Settings
from .core.validation import Cancelled, ToolError

logger = logging.getLogger(__name__)


COMMAND_GROUPS = {
    "project": project,
    "config": config,
    "sandbox": sandbox,
    "t3": t3,
    "review": review,
}


def root_flags(parser):
    """Register flags shared by all command groups; place them before the group name."""
    parser.add_argument("--settings-file")
    parser.add_argument("--config-root")
    parser.add_argument("--repo-root")
    parser.add_argument("--workspace-root")
    parser.add_argument("--state-root")
    parser.add_argument("--reviews-root")


def add_confirmation_flag(parser):
    """Add the opt-in flag for skipping routine confirmations, not security-critical T3 prompts."""
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip routine confirmation; upstream T3 install still prompts",
    )


def add_project_arguments(parser, *, include_base=False):
    """Register the project identifier, source and provider overrides, and optional base branch."""
    parser.add_argument("project")
    parser.add_argument("--repo", help="Authoritative local checkout")
    parser.add_argument("--sandbox", help="Override sandbox name")
    parser.add_argument(
        "--provider", choices=("auto", "generic", "github", "gitlab", "bitbucket")
    )

    if include_base:
        parser.add_argument("--base")


def register_setup_commands(commands):
    """Register installation, global sbx configuration, diagnostics and settings initialization."""
    install_parser = commands.add_parser(
        "install", help="Install a supported external prerequisite"
    )
    install_parser.add_argument("dependency", choices=["sbx"])
    install_parser.add_argument("--dry-run", action="store_true")
    add_confirmation_flag(install_parser)

    configure_parser = commands.add_parser("configure")
    configure_parser.add_argument("dependency", choices=["sbx"])
    configure_parser.add_argument("--dry-run", action="store_true")
    add_confirmation_flag(configure_parser)

    commands.add_parser("doctor")

    settings_parser = commands.add_parser("settings")
    settings_parser.add_argument("action", choices=["init"])
    settings_parser.add_argument("--destination")


def register_project_commands(commands):
    """Register the host-side project initialization, fast-forward sync and review commands."""
    actions = commands.add_parser("project").add_subparsers(
        dest="action", required=True
    )

    init_parser = actions.add_parser("init")
    add_project_arguments(init_parser)
    init_parser.add_argument("--refs")
    init_parser.add_argument("--profile")
    add_confirmation_flag(init_parser)

    sync_parser = actions.add_parser("sync")
    add_project_arguments(sync_parser, include_base=True)

    review_parser = actions.add_parser("review")
    add_project_arguments(review_parser, include_base=True)
    review_parser.add_argument("branch")
    review_parser.add_argument("--mode", choices=["staged", "branch", "diff"])
    review_parser.add_argument(
        "--editor", help='Executable and args, e.g. "code --wait"'
    )
    review_parser.add_argument("--no-editor", action="store_true")


def register_sandbox_commands(commands):
    """Register VM creation and stop-with-snapshot commands."""
    actions = commands.add_parser("sandbox").add_subparsers(
        dest="action", required=True
    )

    create_parser = actions.add_parser("create")
    create_parser.add_argument("sandbox")
    create_parser.add_argument(
        "--repo", help="Existing staging checkout; omit for mountless"
    )
    create_parser.add_argument("--refs")
    create_parser.add_argument("--profile")
    add_confirmation_flag(create_parser)

    stop_parser = actions.add_parser("stop")
    stop_parser.add_argument("sandbox")
    add_confirmation_flag(stop_parser)


def register_t3_commands(commands):
    """Register guest T3 provisioning, foreground tunnel and server stop commands."""
    actions = commands.add_parser("t3").add_subparsers(dest="action", required=True)

    install_parser = actions.add_parser("install")
    install_parser.add_argument("sandbox")
    install_parser.add_argument("--version")
    add_confirmation_flag(install_parser)

    start_parser = actions.add_parser("start")
    start_parser.add_argument("sandbox")
    start_parser.add_argument("--port", type=int, default=3773)

    stop_parser = actions.add_parser(
        "stop", help="Stop managed T3 without stopping the VM"
    )
    stop_parser.add_argument("sandbox")
    stop_parser.add_argument(
        "--yes", action="store_true", help="Skip routine shutdown confirmation"
    )


def register_config_commands(commands):
    """Register starter-pack creation, upgrades, deployment and dry review."""
    actions = commands.add_parser("config").add_subparsers(dest="action", required=True)

    for action in ("init", "upgrade"):
        action_parser = actions.add_parser(action)
        action_parser.add_argument("--destination")
        action_parser.add_argument("--starter-pack")

    for action in ("sync", "review"):
        action_parser = actions.add_parser(action)
        action_parser.add_argument("sandbox")
        action_parser.add_argument("--profile")

        if action == "sync":
            action_parser.add_argument("--replace-managed", action="store_true")
            add_confirmation_flag(action_parser)


def register_review_commands(commands):
    """Register saved patch listing, replay and deletion commands."""
    actions = commands.add_parser("review").add_subparsers(dest="action", required=True)

    actions.add_parser("list")

    open_parser = actions.add_parser("open")
    open_parser.add_argument("identifier")
    open_parser.add_argument("--mode", choices=["staged", "branch", "diff"])
    open_parser.add_argument("--repo")
    open_parser.add_argument("--editor")
    open_parser.add_argument("--no-editor", action="store_true")
    open_parser.add_argument(
        "--cleanup-on-exit",
        action="store_true",
        help="Only with a foreground editor/wait flag",
    )

    remove_parser = actions.add_parser("remove")
    remove_parser.add_argument("identifier")
    add_confirmation_flag(remove_parser)


def parser():
    """Build the argparse command tree without performing any filesystem or network actions."""
    root_parser = argparse.ArgumentParser(prog="sbx-tools")
    root_parser.add_argument("--version", action="version", version=__version__)
    root_flags(root_parser)

    commands = root_parser.add_subparsers(dest="group", required=True)

    register_setup_commands(commands)
    register_project_commands(commands)
    register_sandbox_commands(commands)
    register_t3_commands(commands)
    register_config_commands(commands)
    register_review_commands(commands)

    return root_parser


def main(argv=None):
    """Parse arguments, establish private file permissions and dispatch the requested operation.

    Return a shell-compatible exit code. Report command failures without printing raw
    subprocess arguments, which may contain guest payloads. Restore the previous umask
    even when the operation fails.
    """
    args = parser().parse_args(argv)
    configure_logging()
    # Private host artifacts may contain source code, conversation logs or
    # local paths. Mask group/other permissions on newly created files and
    # directories, including child processes. Restore the caller's mask on exit.
    previous_umask = os.umask(0o077)
    try:
        if args.group == "settings":
            settings_command.dispatch(args)
            return 0

        settings = Settings.load(args)

        if args.group == "install":
            install.install_sbx(args.dry_run, args.yes)
        elif args.group == "configure":
            install.configure_sbx(args.dry_run, args.yes)
        elif args.group == "doctor":
            install.doctor(settings)
        else:
            COMMAND_GROUPS[args.group].dispatch(args, settings)

        return 0
    except Cancelled as exc:
        logger.warning("%s", exc)
        return 1
    except KeyboardInterrupt:
        logger.error("Interrupted.")
        return 130
    except subprocess.CalledProcessError as exc:
        # Never echo a raw command containing guest payloads/credentials.
        logger.error(
            "sbx-tools: external command failed (exit %s); inspect preceding output",
            exc.returncode,
        )
        return 1
    except (
        ToolError,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        EOFError,
        tarfile.TarError,
    ) as exc:
        logger.error("sbx-tools: %s", exc)
        return 1
    finally:
        os.umask(previous_umask)
