"""Create an initial user settings file without overwriting existing files."""

import logging
import os
from argparse import ArgumentError
from pathlib import Path

from ..core.settings import EXAMPLE_SETTINGS

logger = logging.getLogger(__name__)


def dispatch(args):
    """Write the example TOML to an explicit or default settings location.

    Does not load settings first: the requested file may not exist yet.
    Exclusive creation refuses an existing destination.
    """
    if args.action == "init":
        return init(args)

    raise ArgumentError(None, f"Invalid action: settings {args.action}")


def init(args):
    destination = Path(
        args.destination
        or args.settings_file
        or os.environ.get(
            "SBX_TOOLS_SETTINGS", str(Path.home() / ".config/sbx-tools/config.toml")
        )
    ).expanduser()

    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x") as stream:
        stream.write(EXAMPLE_SETTINGS)

    logger.info("Created %s; edit before use.", destination)
