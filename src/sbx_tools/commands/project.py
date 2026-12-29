"""Project command dispatch."""

from argparse import ArgumentError

from ..services import git, review


def dispatch(args, settings):
    """Dispatch project setup, source-to-staging fast-forward sync, or committed agent change review."""
    if args.action == "init":
        return git.init(settings, args.project, args.refs, args.yes)
    elif args.action == "sync":
        return git.sync(settings, args.project, args.base)
    elif args.action == "review":
        return review.make(
            settings, args.project, args.branch, args.base, args.mode, args.no_editor
        )

    raise ArgumentError(None, f"Invalid action: sandbox {args.action}")
