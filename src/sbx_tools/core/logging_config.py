"""Configure human-readable CLI diagnostics separately from command data."""

import logging


def configure_logging():
    """Send INFO and higher diagnostics to stderr, leaving stdout for data.

    Configure only at the CLI entry point; importing service modules must not
    configure the application or emit logs. Do not log raw command arguments,
    credentials, guest payloads, or environment variables.
    """
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
