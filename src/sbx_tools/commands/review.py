from argparse import ArgumentError

from ..services import review


def dispatch(args, settings):
    """Dispatch listing, opening or removal of persistent review artifacts."""
    if args.action == "list":
        return review.list_reviews(settings)
    elif args.action == "open":
        return review.open_review(
            settings,
            args.identifier,
            args.mode,
            args.repo,
            args.no_editor,
            args.cleanup_on_exit,
        )
    elif args.action == "remove":
        return review.remove(settings, args.identifier, args.yes)

    raise ArgumentError(None, f"Invalid action: review {args.action}")
