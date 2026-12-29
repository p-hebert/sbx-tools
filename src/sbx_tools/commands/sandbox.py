from argparse import ArgumentError

from ..services import lifecycle


def dispatch(args, settings):
    """Create an isolated guest or snapshot its state before stopping it."""
    if args.action == "create":
        return lifecycle.create(
            settings, args.sandbox, args.repo, args.refs, args.profile, args.yes
        )
    elif args.action == "stop":
        return lifecycle.stop(settings, args.sandbox, args.yes)

    raise ArgumentError(None, f"Invalid action: sandbox {args.action}")
