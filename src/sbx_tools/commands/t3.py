from argparse import ArgumentError

from ..services import t3


def dispatch(args, settings):
    """Install guest T3, open a foreground SSH tunnel, or stop the managed server."""
    if args.action == "install":
        return t3.install_t3(settings, args.sandbox, args.yes, args.version)
    elif args.action == "start":
        return t3.start_t3(args.sandbox, args.port)
    elif args.action == "stop":
        return t3.stop_t3(args.sandbox, args.yes)

    raise ArgumentError(None, f"Invalid action: t3 {args.action}")
