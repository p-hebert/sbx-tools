"""Persistent patch+metadata reviews, disposable shallow local checkouts."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path

from ..core.process import confirm, private_dir, run
from ..core.validation import require, validate_project_name
from . import git

logger = logging.getLogger(__name__)

MODES = ("staged", "branch", "diff")


def iso():
    """Return a UTC timestamp suitable for a unique review directory name."""
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def digest(data):
    """Return the SHA-256 digest of a patch's exact bytes."""
    return hashlib.sha256(data).hexdigest()


def commit_id(value):
    """Validate a full SHA-1 or SHA-256 Git object identifier before reuse."""
    require(
        isinstance(value, str)
        and re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64})", value),
        "Invalid full Git object ID",
    )
    return value


def artifact_dir(settings, identifier):
    """Resolve a PROJECT/ID review directory; reject traversal and direct symlinks."""
    parts = identifier.split("/")
    require(len(parts) == 2, "Review ID must be PROJECT/ID")
    for path_component in parts:
        validate_project_name(path_component)

    root = settings.reviews
    result = root / parts[0] / parts[1]
    require(
        not any(
            path_component.is_symlink()
            for path_component in (root, root / parts[0], result)
        ),
        "Refusing symlinked review path",
    )
    return result


def make(settings, project, task, base=None, mode=None, no_editor=False):
    """Fetch committed agent work, save its binary-capable patch and JSON metadata, optionally open it.

    Use the unique merge base, not the current base tip, as checkout revision.
    The manifest records the exact target tree and patch digest for replay.
    Only the selected review directory persists; the authoritative index is untouched.
    """
    mode = mode or settings.get(
        "mode", "staged", project=project, section="review", env="SBX_REVIEW_MODE"
    )
    require(mode in MODES, "Invalid review mode")
    (
        source_repo,
        sandbox,
        base_branch,
        base_tip,
        checkout_revision,
        task,
        target_revision,
        target_ref,
    ) = git.fetch_review(settings, project, task, base)

    patch = git.git(
        source_repo,
        "diff",
        "--binary",
        "--full-index",
        "--no-ext-diff",
        "--no-textconv",
        "--no-color",
        "--no-renames",
        "--src-prefix=a/",
        "--dst-prefix=b/",
        checkout_revision,
        target_revision,
        "--",
        stdout=subprocess.PIPE,
    ).stdout

    identifier = project + "/" + iso() + "-" + uuid.uuid4().hex[:8]
    review_dir = artifact_dir(settings, identifier)
    private_dir(private_dir(settings.reviews) / project)
    review_dir.mkdir(mode=0o700)

    metadata = {
        "schema": 1,
        "id": identifier,
        "project": project,
        "sandbox": sandbox,
        "source_repo": str(source_repo),
        "base_branch": base_branch,
        "base_tip": base_tip,
        "checkout_rev": checkout_revision,
        "target_branch": task,
        "target_rev": target_revision,
        "target_ref": target_ref,
        "target_tree": git.text(source_repo, "rev-parse", target_revision + "^{tree}"),
        "patch_sha256": digest(patch),
        "mode": mode,
        "created_utc": iso(),
    }

    (review_dir / "review.patch").write_bytes(patch)
    (review_dir / "review.json").write_text(json.dumps(metadata, indent=2) + "\n")
    logger.info("Review %s: %s", identifier, review_dir)

    if mode == "diff":
        sys.stdout.buffer.write(patch)
    elif not no_editor:
        open_review(settings, identifier, mode=mode)

    return identifier


def load(settings, identifier):
    """Read and validate the patch and metadata, returning both without applying them.

    Check identity, full commit IDs, schema and patch SHA-256. The digest detects
    accidental modification, not a malicious change to both files.
    """
    review_dir = artifact_dir(settings, identifier)
    for artifact in (review_dir / "review.json", review_dir / "review.patch"):
        require(
            artifact.is_file() and not artifact.is_symlink(),
            f"Missing or unsafe review file: {artifact}",
        )

    metadata = json.loads((review_dir / "review.json").read_text())
    patch = (review_dir / "review.patch").read_bytes()
    require(
        metadata.get("schema") == 1 and metadata.get("id") == identifier,
        "Invalid review metadata",
    )

    for field in ("checkout_rev", "target_rev", "target_tree", "base_tip"):
        commit_id(metadata[field])

    require(
        digest(patch) == metadata.get("patch_sha256"),
        "Patch hash mismatch; refusing to apply",
    )
    require(
        metadata.get("project") == identifier.split("/")[0], "Review project mismatch"
    )
    return metadata, patch


def clean_git_env():
    # No credential helpers, user hooks, external filters or ambient repository override.
    """Remove ambient Git configuration and credentials from the disposable review Git environment.

    Allow only file protocol and disable global/system configuration and prompts.
    Repository-specific hooks and recursive submodules are disabled during checkout.
    """
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_ALLOW_PROTOCOL="file",
    )
    return env


def open_review(
    settings, identifier, mode=None, repo=None, no_editor=False, cleanup=False
):
    """Replay the saved review in a disposable shallow Git checkout, or emit raw diff bytes.

    Fetch the exact base (staged mode) or target commit (branch mode) from a local
    repo. Apply the patch to the independent index and worktree only in staged mode,
    then compare the resulting tree to metadata. Launch the configured editor unless
    requested otherwise; clean up on failure or explicitly after editor exit.
    """
    metadata, patch = load(settings, identifier)
    mode = mode or metadata["mode"]
    require(mode in MODES, "Invalid review mode")

    if mode == "diff":
        sys.stdout.buffer.write(patch)
        return None

    source = Path(repo or metadata["source_repo"]).expanduser().resolve(strict=True)
    git.require_checkout(source)
    revision = metadata["checkout_rev"] if mode == "staged" else metadata["target_rev"]

    temporary_directory = Path(tempfile.mkdtemp(prefix="sbx-review-"))
    checkout = temporary_directory / "checkout"
    env = clean_git_env()
    try:
        # An empty local repository + depth=1 fetch of the exact object is a
        # shallow checkout, without inheriting remote configuration or hooks.
        run("git", "init", "--template=", "-b", "review", checkout, env=env)

        def review_git(*a, **kw):
            """Run Git in the temporary checkout with its restricted environment."""
            return run("git", "-C", checkout, *a, env=env, **kw)

        review_git("config", "--local", "core.hooksPath", os.devnull)
        review_git("config", "--local", "core.fsmonitor", "false")
        review_git("config", "--local", "submodule.recurse", "false")
        review_git(
            "fetch",
            "--depth=1",
            "--no-tags",
            "--no-recurse-submodules",
            "--",
            source.as_uri(),
            revision,
        )

        fetched_revision = review_git(
            "rev-parse", "FETCH_HEAD^{commit}", stdout=subprocess.PIPE, text=True
        ).stdout.strip()
        require(
            fetched_revision == revision,
            "Fetched a different commit; refusing checkout",
        )
        review_git("checkout", "--detach", "--no-recurse-submodules", revision)

        if mode == "staged" and patch:
            review_git("apply", "--check", "--index", "--binary", "-", input=patch)
            review_git("apply", "--index", "--binary", "-", input=patch)

        tree = review_git(
            "write-tree", stdout=subprocess.PIPE, text=True
        ).stdout.strip()
        require(
            tree == metadata["target_tree"],
            "Review index differs from recorded target tree",
        )
        # Ignore inferred remotes; no remote is set, no push command.
        if mode == "branch":
            logger.info(
                "Branch view is a shallow checkout of exact target, not a commit-history reconstruction."
            )

        logger.info("Disposable checkout: %s", checkout)
        logger.warning(
            "Treat generated files as untrusted. Use restricted editor mode; do not execute workspace tasks."
        )
        if not no_editor:
            run(*settings.editor(metadata["project"]), str(checkout))
            if cleanup:
                shutil.rmtree(temporary_directory)
                return None

        # Some editors return before the user closes the window. Retain the
        # temporary folder unless explicitly asked to clean after editor exit.
        logger.info("Temporary directory retained; remove it when finished.")
        return checkout
    except BaseException:
        shutil.rmtree(temporary_directory, ignore_errors=True)
        raise


def list_reviews(settings):
    """List valid persisted reviews, warning about unreadable artifacts without applying them."""
    root = settings.reviews
    if not root.is_dir():
        logger.info("No saved reviews")
        return

    require(not root.is_symlink(), "Refusing symlinked review root")
    for review_dir in sorted(root.glob("*/*")):
        if (
            review_dir.is_dir()
            and not review_dir.is_symlink()
            and not review_dir.parent.is_symlink()
        ):
            identifier = f"{review_dir.parent.name}/{review_dir.name}"
            try:
                metadata, _ = load(settings, identifier)
                logger.info(
                    "%s  %s  %s  %s",
                    identifier,
                    metadata["target_branch"],
                    metadata["target_rev"][:12],
                    metadata["mode"],
                )
            except (ValueError, RuntimeError, OSError, KeyError) as exc:
                logger.warning("%s: unreadable (%s)", identifier, exc)


def remove(settings, identifier, yes=False):
    """Remove only a review's validated patch and JSON after confirmation; leave Git refs intact."""
    load(settings, identifier)
    review_dir = artifact_dir(settings, identifier)
    require(
        {artifact.name for artifact in review_dir.iterdir()}
        == {"review.patch", "review.json"},
        "Unexpected artifacts; inspect manually",
    )
    confirm(f"Delete saved review {identifier}?", yes)
    for artifact in (review_dir / "review.patch", review_dir / "review.json"):
        artifact.unlink()

    review_dir.rmdir()
