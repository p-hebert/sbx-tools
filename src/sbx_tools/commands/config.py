from argparse import ArgumentError

from ..services import configuration


def dispatch(args, settings):
    """Dispatch config initialization or upgrade locally, or review/sync a committed configuration into a guest."""
    if args.action == "init":
        return configuration.init(settings, args.destination, args.starter_pack)
    elif args.action == "upgrade":
        return configuration.upgrade(settings, args.destination, args.starter_pack)
    elif args.action in ("sync", "review"):
        return configuration.sync(
            settings=settings,
            sandbox=args.sandbox,
            profile=args.profile,
            review=args.action == "review",
            force=getattr(args, "replace_managed", False),
            yes=getattr(args, "yes", False),
        )

    raise ArgumentError(None, f"Invalid action: config {args.action}")
