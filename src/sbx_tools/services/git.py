"""Provider-neutral source/staging flow. No remote publishing."""

import fcntl
import json
import logging
import os
import re
import shutil
import tempfile
from pathlib import Path
from urllib.parse import urlsplit

from ..core.process import capture, confirm, private_dir, run
from ..core.validation import require, validate_project_name, validate_sandbox_name

logger = logging.getLogger(__name__)


PROVIDER_HOSTS = {
    "github": "github.com",
    "gitlab": "gitlab.com",
    "bitbucket": "bitbucket.org",
}


PROJECT_PHASES = (
    "planned",
    "staging_ready",
    "sandbox_ready",
    "t3_ready",
    "complete",
)


def resolve_git_provider(requested, remote, config):
    """Classify origin hostname as GitHub, GitLab, Bitbucket or generic; honor an explicit override.

    This is metadata only, including for self-hosted domains. It performs no API
    request, authentication or remote publishing.
    """
    require(
        requested in ("auto", "generic", *PROVIDER_HOSTS), "Unknown hosting provider"
    )
    if requested != "auto":
        return requested

    hostname = ""
    if "://" in remote:
        hostname = urlsplit(remote).hostname or ""
    else:
        ssh_remote_match = re.match(r"^(?:[^@/]+@)?([^:/]+):[^/].*", remote)
        if ssh_remote_match:
            hostname = ssh_remote_match.group(1)

    for provider, host in PROVIDER_HOSTS.items():
        if (
            hostname.lower()
            == str(config.get(provider, {}).get("hostname", host)).lower()
        ):
            return provider

    return "generic"


def git(repo, *args, **kw):
    """Execute native Git in the specified checkout using argument vectors."""
    return run("git", "-C", repo, *args, **kw)


def text(repo, *args, **kw):
    """Return trimmed textual stdout from a checked Git command."""
    return capture("git", "-C", repo, *args, **kw)


def branch(ref):
    """Validate a branch name with Git's own ref-format rules."""
    require(isinstance(ref, str) and not ref.startswith("-"), "Invalid Git branch")
    run("git", "check-ref-format", "refs/heads/" + ref)
    return ref


def project_paths(settings, project):
    """Resolve authoritative checkout, staging checkout and sandbox name for a project.

    The source requires an explicit path, root, or previously saved record; no
    repository location is assumed. Staging defaults to ~/ai-workspace/PROJECT.
    Return resolved absolute paths and a validated sandbox name.
    """
    validate_project_name(project)
    registry = settings.records / (project + ".json")
    saved = read_project_record(registry) or {}
    project_settings = settings.project(project)
    # An authoritative repository is never guessed from a home-directory layout.
    # A saved mapping preserves custom paths across invocations.
    explicit_repo = getattr(settings.args, "repo", None)
    explicit_root = getattr(settings.args, "repo_root", None)
    env_repo = os.environ.get("SBX_PROJECT_REPO")
    env_root = os.environ.get("SBX_REPO_ROOT")
    configured_repo = project_settings.get("repo")
    configured_root = project_settings.get("repositories")
    global_root = settings.raw.get("paths", {}).get("repositories")

    source_path = (
        explicit_repo
        or (Path(explicit_root) / project if explicit_root else None)
        or env_repo
        or (Path(env_root) / project if env_root else None)
        or configured_repo
        or (Path(configured_root) / project if configured_root else None)
        or saved.get("repo")
        or (Path(global_root) / project if global_root else None)
    )
    require(
        source_path,
        "Authoritative repository is not configured; use --repo PATH, "
        "--repo-root PATH, or set [paths].repositories / [projects.NAME].repo",
    )
    authoritative = Path(source_path).expanduser().resolve()

    workspace_root = settings.path(
        "workspace",
        "ai-workspace",
        project=project,
        env="SBX_WORKSPACE_ROOT",
        arg="workspace_root",
    )

    stage_override = (
        getattr(settings.args, "workspace_root", None)
        or os.environ.get("SBX_WORKSPACE_ROOT")
        or project_settings.get("workspace")
    )
    stage = (
        Path(
            workspace_root / project
            if stage_override
            else saved.get("stage", workspace_root / project)
        )
        .expanduser()
        .resolve()
    )

    sandbox = validate_sandbox_name(
        getattr(settings.args, "sandbox", None)
        or project_settings.get("sandbox")
        or saved.get("sandbox")
        or "codex-" + re.sub(r"[._]", "-", project.lower())
    )
    return authoritative, stage, sandbox


def require_checkout(repo):
    """Require an ordinary main checkout with a .git directory, not a linked worktree."""
    require((repo / ".git").is_dir(), f"Expected main Git checkout: {repo}")


def read_project_record(path):
    """Read a host-owned project journal without following a symlink."""
    require(not path.is_symlink(), "Refusing symlinked project record")
    if not path.exists():
        return None

    require(path.is_file(), "Project record is not a regular file")
    record = json.loads(path.read_text())
    require(isinstance(record, dict), "Invalid project record")
    return record


def save_project_record(path, record):
    """Atomically replace the private journal after a successful checkpoint."""
    require(not path.is_symlink(), "Refusing symlinked project record")
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            json.dump(record, stream, indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())

        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def prepare_staging(source_repo, staging_repo, phase):
    """Create missing staging resources, or validate and retain existing ones.

    Clone into a temporary sibling so a failed clone does not leave an
    incomplete destination. Never overwrite an existing checkout or remote.
    """
    remotes = text(source_repo, "remote").splitlines()
    if "ai-staging" in remotes:
        require(
            text(source_repo, "remote", "get-url", "--all", "ai-staging")
            == str(staging_repo),
            "Unexpected ai-staging remote; inspect manually",
        )

    if staging_repo.exists() or staging_repo.is_symlink():
        require(not staging_repo.is_symlink(), "Refusing symlinked staging checkout")
        require_checkout(staging_repo)
        require(
            text(staging_repo, "remote", "get-url", "--all", "origin")
            == str(source_repo),
            "Unexpected staging origin; inspect manually",
        )
        logger.info("Retaining existing staging checkout")
    else:
        require(
            phase == "planned" and "ai-staging" not in remotes,
            "Previously created staging checkout is missing; restore it manually",
        )
        require(
            not text(source_repo, "status", "--porcelain"),
            "Authoritative checkout is dirty",
        )
        text(source_repo, "rev-parse", "--verify", "HEAD^{commit}")
        require(
            text(source_repo, "symbolic-ref", "--quiet", "--short", "HEAD"),
            "Check out a branch first",
        )
        staging_repo.parent.mkdir(parents=True, exist_ok=True)
        temporary = Path(
            tempfile.mkdtemp(
                prefix=f".{staging_repo.name}.clone-", dir=staging_repo.parent
            )
        )
        try:
            run("git", "clone", "--no-local", "--", source_repo, temporary)
            require(
                not staging_repo.exists() and not staging_repo.is_symlink(),
                "Staging appeared during clone; refusing to replace it",
            )
            temporary.rename(staging_repo)
        finally:
            # Remove only the temporary directory created by this invocation.
            if temporary.exists():
                shutil.rmtree(temporary)

    if "ai-staging" not in remotes:
        require(
            phase == "planned",
            "Previously created ai-staging remote is missing; restore it manually",
        )
        git(source_repo, "remote", "add", "ai-staging", staging_repo)

    verify(source_repo, staging_repo)


def init(settings, project, refs=None, yes=False):
    """Initialize or resume a project without replacing existing resources.

    Serialize initialization of the same project with a host-side lock.
    Existing mappings must match the requested paths. Record each completed
    step atomically, and never infer VM ownership from its name alone.
    """
    validate_project_name(project)
    records = private_dir(settings.records)
    record_path = records / f"{project}.json"
    lock_path = records / f"{project}.lock"
    # O_NOFOLLOW prevents locking an unrelated symlink target.
    fd = os.open(lock_path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            require(False, f"Another initializer is running for {project}")

        initialize_project(settings, project, record_path, refs, yes)


def initialize_project(settings, project, record_path, refs=None, yes=False):
    """Reconcile the journal with actual local Git and VM state, then resume.

    A successful rerun is a no-op. A failed or cancelled step retains the
    prior checkpoint. Missing previously recorded resources, conflicts and
    changed sandbox IDs are refused, not automatically recreated.
    """
    from . import lifecycle, sbx, t3

    source_repo, staging_repo, sandbox = project_paths(settings, project)
    require_checkout(source_repo)
    require(
        source_repo != staging_repo
        and source_repo not in staging_repo.parents
        and staging_repo not in source_repo.parents,
        "Authoritative and staging checkouts must be separate",
    )
    record = read_project_record(record_path)
    existing_sandboxes = capture("sbx", "ls", "-q").splitlines()
    configured_profile = getattr(settings.args, "profile", None) or settings.project(
        project
    ).get("config_profile")
    refs_path = str(Path(refs).expanduser().resolve(strict=True)) if refs else None

    if record is None:
        require(
            not staging_repo.exists() and not staging_repo.is_symlink(),
            "Unregistered staging checkout exists; inspect manually",
        )
        require(
            "ai-staging" not in text(source_repo, "remote").splitlines(),
            "Unregistered ai-staging remote exists; inspect manually",
        )
        require(
            sandbox not in existing_sandboxes,
            "Unregistered sandbox exists; inspect manually",
        )

        origin = git(
            source_repo,
            "remote",
            "get-url",
            "origin",
            check=False,
            capture_output=True,
            text=True,
        )
        requested = settings.get(
            "provider", "auto", project=project, env="SBX_PROVIDER"
        )
        provider = resolve_git_provider(
            requested,
            origin.stdout.strip() if origin.returncode == 0 else "",
            settings.raw.get("providers", {}),
        )
        record = {
            "repo": str(source_repo),
            "stage": str(staging_repo),
            "sandbox": sandbox,
            "provider": provider,
            "refs": refs_path,
            "profile": configured_profile,
            "phase": "planned",
            "sandbox_id": None,
        }
        # Persist intent before cloning or creating any guest resources.
        save_project_record(record_path, record)
    else:
        require(
            record.get("repo") == str(source_repo)
            and record.get("stage") == str(staging_repo)
            and record.get("sandbox") == sandbox,
            "Project mapping changed; inspect manually rather than reusing resources",
        )
        if "refs" in record:
            require(
                refs is None or refs_path == record["refs"],
                "Reference mount differs from project record",
            )
            refs_path = record["refs"]

        if "profile" in record:
            require(
                configured_profile is None or configured_profile == record["profile"],
                "Configuration profile differs; use config sync to change it",
            )
            configured_profile = record["profile"]

        requested = settings.get(
            "provider", "auto", project=project, env="SBX_PROVIDER"
        )
        require(
            requested == "auto" or requested == record.get("provider"),
            "Provider differs from project record",
        )
        # Pre-journal releases wrote this mapping only after creating both
        # Git resources. Their VM identity must be verified and confirmed.
        record.setdefault("phase", "staging_ready")
        record.setdefault("sandbox_id", None)
        record.setdefault("refs", refs_path)
        record.setdefault("profile", configured_profile)
        require(
            record["phase"] in PROJECT_PHASES,
            "Unknown project initialization checkpoint",
        )
        require(
            record["sandbox_id"] is None or isinstance(record["sandbox_id"], str),
            "Invalid recorded sandbox ID",
        )

    phase = record["phase"]
    require(
        phase not in ("sandbox_ready", "t3_ready", "complete")
        or bool(record["sandbox_id"]),
        "Project checkpoint lacks a sandbox ID; inspect manually",
    )
    # A recorded VM must never be silently replaced if it has disappeared.
    if sandbox not in existing_sandboxes:
        require(
            record["sandbox_id"] is None and phase in ("planned", "staging_ready"),
            "Previously created sandbox is missing; inspect manually",
        )

    try:
        prepare_staging(source_repo, staging_repo, phase)
        if phase == "planned":
            record["phase"] = "staging_ready"
            save_project_record(record_path, record)

        if sandbox in existing_sandboxes:
            identity = sbx.inspect_project(
                sandbox, staging_repo, refs_path, record["sandbox_id"]
            )
            if record["sandbox_id"] is None:
                # Legacy record or a crash between VM creation and checkpoint.
                # Mounts match, but ownership of the original VM is not proven.
                confirm(
                    f"Reuse verified sandbox {sandbox} (ID {identity}) for this project?"
                )

            if phase == "complete":
                logger.info(
                    "Project %s is already initialized; no changes made", project
                )
                return
        else:
            lifecycle.create_vm(sandbox, staging_repo, refs_path)
            identity = sbx.inspect_project(sandbox, staging_repo, refs_path)

        record["sandbox_id"] = identity
        if phase in ("planned", "staging_ready"):
            record["phase"] = "sandbox_ready"

        save_project_record(record_path, record)

        if record["phase"] == "sandbox_ready":
            t3.install_t3(settings, sandbox, yes=yes)
            record["phase"] = "t3_ready"
            save_project_record(record_path, record)
        else:
            # Configuration deployment can be resumed after a stopped VM.
            sbx.start(sandbox)

        lifecycle.deploy_config(settings, sandbox, configured_profile, yes)
        record["phase"] = "complete"
        save_project_record(record_path, record)
        logger.info("Project %s initialized", project)
    except BaseException:
        logger.warning(
            "Project initialization incomplete; rerun project init %s after addressing the preceding error. Existing resources are retained.",
            project,
        )
        raise


def verify(src, stage):
    """Check both local repositories and verify that their origin/ai-staging remotes point to each other."""
    require_checkout(src)
    require_checkout(stage)
    require(
        text(stage, "remote", "get-url", "--all", "origin") == str(src),
        "Unexpected staging origin; inspect",
    )
    require(
        text(src, "remote", "get-url", "--all", "ai-staging") == str(stage),
        "Unexpected ai-staging remote; inspect",
    )


def base_branch(settings, project, resolved=None):
    """Resolve and validate the branch used as the synchronization and review base."""
    return branch(
        resolved
        or settings.get(
            "base_branch", "main", project=project, env="SBX_BASE_BRANCH", arg="base"
        )
    )


def sync(settings, project, base=None):
    """Fast-forward the clean staging branch from the authoritative local checkout.

    Fetch only the selected base ref from the local origin. Reject divergence,
    never reset or overwrite staging work, and never fetch from a hosting service.
    Agents can fetch the updated local origin in their private clones afterwards.
    """
    source_repo, staging_repo, _ = project_paths(settings, project)
    require_checkout(source_repo)
    require_checkout(staging_repo)
    require(
        text(staging_repo, "remote", "get-url", "origin") == str(source_repo),
        "Unexpected staging origin",
    )

    base = base_branch(settings, project, base)
    text(source_repo, "rev-parse", "--verify", f"refs/heads/{base}^{{commit}}")
    require(
        text(staging_repo, "symbolic-ref", "--quiet", "--short", "HEAD") == base,
        "Staging on different branch",
    )
    require(not text(staging_repo, "status", "--porcelain"), "Staging is dirty")

    target_ref = f"refs/remotes/origin/{base}"
    git(
        staging_repo, "fetch", "--no-tags", "origin", f"+refs/heads/{base}:{target_ref}"
    )

    if (
        git(
            staging_repo,
            "rev-parse",
            "--verify",
            "-q",
            "HEAD",
            check=False,
            capture_output=True,
        ).returncode
        == 0
    ):
        require(
            git(
                staging_repo,
                "merge-base",
                "--is-ancestor",
                "HEAD",
                target_ref,
                check=False,
            ).returncode
            == 0,
            "Staging ahead/divergent",
        )

    git(staging_repo, "merge", "--ff-only", target_ref)
    logger.info("Staging synced; in guest fetch origin and branch from origin/%s", base)


def fetch_review(settings, project, task, base=None):
    """Fetch a committed guest task through staging and calculate its unique merge base.

    Fetch only remote-tracking refs into the host repositories; never check out
    or stage changes in the authoritative working tree. Return source path,
    sandbox, base branch/tip, merge base, task branch, target commit and fetched ref.
    """
    source_repo, staging_repo, sandbox = project_paths(settings, project)
    verify(source_repo, staging_repo)
    task = branch(task)

    base = base_branch(settings, project, base)
    remote = "sandbox-" + sandbox
    stage_ref = f"refs/remotes/{remote}/{task}"
    review_ref = f"refs/remotes/ai-staging/{task}"
    base_ref = f"refs/heads/{base}"
    base_commit = text(source_repo, "rev-parse", "--verify", base_ref + "^{commit}")
    text(staging_repo, "remote", "get-url", remote)
    git(staging_repo, "fetch", "--no-tags", remote, f"+refs/heads/{task}:{stage_ref}")
    git(source_repo, "fetch", "--no-tags", "ai-staging", f"+{stage_ref}:{review_ref}")
    target_commit = text(source_repo, "rev-parse", "--verify", review_ref + "^{commit}")
    merge_bases = text(
        source_repo, "merge-base", "--all", base_commit, target_commit
    ).splitlines()
    require(
        len(merge_bases) == 1,
        "Expected exactly one merge base; inspect history manually",
    )
    return (
        source_repo,
        sandbox,
        base,
        base_commit,
        merge_bases[0],
        task,
        target_commit,
        review_ref,
    )
