"""Project mapping, staging and committed-ref transfer on disposable local Git data."""

import json
import stat
import subprocess
from unittest.mock import patch

import pytest

from sbx_tools.core.validation import ToolError
from sbx_tools.services import git


@pytest.mark.parametrize(
    ("requested", "remote", "expected"),
    [
        ("auto", "https://GITHUB.com/user/repo", "github"),
        ("auto", "git@gitlab.com:group/repo.git", "gitlab"),
        ("auto", "ssh://git@code.example.invalid/team/app", "bitbucket"),
        ("auto", "/local/checkout", "generic"),
        ("generic", "https://github.com/user/repo", "generic"),
    ],
    ids=["https", "scp", "custom", "local", "override"],
)
def test_provider_is_metadata_when_origin_varies(requested, remote, expected):
    config = {"bitbucket": {"hostname": "code.example.invalid"}}
    assert git.resolve_git_provider(requested, remote, config) == expected


@pytest.mark.parametrize("name", ["-option", None])
def test_branch_rejects_invalid_name_before_git_when_argument_is_unsafe(name):
    with (
        patch.object(git, "run", autospec=True) as run,
        pytest.raises(ToolError, match="^Invalid Git branch$"),
    ):
        git.branch(name)
    run.assert_not_called()


def test_paths_require_explicit_source_when_no_mapping_exists(settings, tmp_path):
    with pytest.raises(ToolError, match="Authoritative repository is not configured"):
        git.project_paths(settings, "A.b_c")
    settings.raw = {"paths": {"repositories": str(tmp_path / "repos")}}
    assert git.project_paths(settings, "A.b_c") == (
        tmp_path / "repos/A.b_c",
        tmp_path / "ai-workspace/A.b_c",
        "codex-a-b-c",
    )


def test_paths_prefer_explicit_layers_when_saved_mapping_exists(
    settings, tmp_path, monkeypatch
):
    settings.records.mkdir(parents=True)
    saved = {
        "repo": str(tmp_path / "original"),
        "stage": str(tmp_path / "stage"),
        "sandbox": "old",
    }
    (settings.records / "app.json").write_text(json.dumps(saved))
    settings.raw = {
        "paths": {"repositories": "~/global", "workspace": "~/global-stage"}
    }
    assert git.project_paths(settings, "app") == (
        tmp_path / "original",
        tmp_path / "stage",
        "old",
    )

    settings.raw["projects"] = {
        "app": {"repo": "~/project", "workspace": "~/work", "sandbox": "new"}
    }
    assert git.project_paths(settings, "app") == (
        tmp_path / "project",
        tmp_path / "work/app",
        "new",
    )

    monkeypatch.setenv("SBX_PROJECT_REPO", "~/env")
    monkeypatch.setenv("SBX_WORKSPACE_ROOT", "~/env-work")
    assert git.project_paths(settings, "app") == (
        tmp_path / "env",
        tmp_path / "env-work/app",
        "new",
    )

    settings.args.repo_root = "~/cli"
    settings.args.workspace_root = "~/cli-work"
    settings.args.sandbox = "override"
    assert git.project_paths(settings, "app") == (
        tmp_path / "cli/app",
        tmp_path / "cli-work/app",
        "override",
    )
    settings.args.repo = "~/exact"
    assert git.project_paths(settings, "app")[0] == tmp_path / "exact"


def test_record_survives_intact_when_publication_fails(tmp_path):
    path = tmp_path / "app.json"
    git.save_project_record(path, {"phase": "planned"})
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with (
        patch.object(git.os, "replace", side_effect=OSError("storage failure")),
        pytest.raises(OSError, match="storage failure"),
    ):
        git.save_project_record(path, {"phase": "complete"})
    assert git.read_project_record(path) == {"phase": "planned"}
    assert list(tmp_path.iterdir()) == [path]


def test_record_is_neither_read_nor_replaced_when_symlinked(tmp_path):
    path = tmp_path / "app.json"
    target = tmp_path / "original"
    target.write_text("{}")
    path.symlink_to(target)
    with pytest.raises(ToolError, match="symlinked project record"):
        git.read_project_record(path)
    with pytest.raises(ToolError, match="symlinked project record"):
        git.save_project_record(path, {"phase": "planned"})
    assert path.is_symlink()
    assert target.read_text() == "{}"


def test_prepare_staging_removes_temporary_clone_when_clone_fails(
    source, tmp_path, local_git
):
    stage = tmp_path / "stage"
    error = subprocess.CalledProcessError(128, ["git", "clone"])
    with (
        patch.object(git, "run", side_effect=error) as run,
        pytest.raises(subprocess.CalledProcessError, match="exit status 128"),
    ):
        git.prepare_staging(source, stage, "planned")
    assert run.call_args.args[:5] == ("git", "clone", "--no-local", "--", source)
    assert not stage.exists()
    assert not list(tmp_path.glob(".stage.clone-*"))
    assert local_git(source, "remote") == ""


def test_prepare_staging_does_not_replace_destination_when_competing_creator_wins(
    source, tmp_path, local_git
):
    stage = tmp_path / "stage"

    def competing_clone(*args):
        stage.mkdir()
        (stage / "other").write_text("keep")

    with (
        patch.object(git, "run", side_effect=competing_clone),
        pytest.raises(ToolError, match="Staging appeared during clone"),
    ):
        git.prepare_staging(source, stage, "planned")
    assert (stage / "other").read_text() == "keep"
    assert not list(tmp_path.glob(".stage.clone-*"))
    assert local_git(source, "remote") == ""


@pytest.fixture
def stage(settings, source, tmp_path, local_git):
    settings.args.repo = str(source)
    dest = tmp_path / "ai-workspace/app"
    git.prepare_staging(source, dest, "planned")
    assert local_git(source, "remote", "get-url", "ai-staging") == str(dest)
    assert local_git(dest, "remote", "get-url", "origin") == str(source)
    return dest


def test_sync_transfers_only_committed_changes_when_source_advances(
    settings, source, stage, local_git
):
    (source / "file").write_text("committed")
    local_git(source, "commit", "-am", "Advance")
    (source / "file").write_text("uncommitted")
    git.sync(settings, "app")
    assert local_git(stage, "rev-parse", "HEAD") == local_git(
        source, "rev-parse", "HEAD"
    )
    assert (stage / "file").read_text() == "committed"
    assert (source / "file").read_text() == "uncommitted"
    assert local_git(stage, "status", "--porcelain") == ""


@pytest.mark.parametrize(
    ("conflict", "reason"),
    [
        ("dirty", "Staging is dirty"),
        ("branch", "Staging on different branch"),
        ("ahead", "Staging ahead/divergent"),
        ("origin", "Unexpected staging origin"),
    ],
)
def test_sync_preserves_staging_when_fast_forward_unsafe(
    settings, source, stage, local_git, conflict, reason
):
    if conflict == "dirty":
        (stage / "file").write_text("edits")
    elif conflict == "branch":
        local_git(stage, "switch", "-c", "other")
    elif conflict == "ahead":
        local_git(stage, "commit", "--allow-empty", "-m", "local")
    else:
        local_git(stage, "remote", "set-url", "origin", source.parent)
    before = local_git(stage, "rev-parse", "HEAD")
    content = (stage / "file").read_bytes()
    with pytest.raises(ToolError, match=reason):
        git.sync(settings, "app")
    assert local_git(stage, "rev-parse", "HEAD") == before
    assert (stage / "file").read_bytes() == content


def test_fetch_review_uses_merge_base_and_preserves_host_edits_when_branches_diverge(
    settings, source, stage, local_git, tmp_path
):
    base = local_git(source, "rev-parse", "HEAD")
    guest = tmp_path / "guest"
    local_git(tmp_path, "clone", "--no-local", stage, guest)
    local_git(stage, "remote", "add", "sandbox-codex-app", guest)
    local_git(guest, "switch", "-c", "task")
    (guest / "file").write_text("work")
    local_git(guest, "commit", "-am", "Task")
    target = local_git(guest, "rev-parse", "HEAD")
    local_git(source, "commit", "--allow-empty", "-m", "New base")
    tip = local_git(source, "rev-parse", "HEAD")
    (source / "file").write_text("indexed")
    local_git(source, "add", "file")
    index = local_git(source, "write-tree")
    (source / "file").write_text("unstaged")
    ref = "refs/remotes/ai-staging/task"

    assert git.fetch_review(settings, "app", "task") == (
        source,
        "codex-app",
        "main",
        tip,
        base,
        "task",
        target,
        ref,
    )
    assert local_git(source, "rev-parse", ref) == target
    assert local_git(source, "branch", "--show-current") == "main"
    assert local_git(source, "rev-parse", "HEAD") == tip
    assert local_git(source, "write-tree") == index
    assert (source / "file").read_text() == "unstaged"


def test_sync_populates_clean_staging_when_branch_has_no_commits(
    settings, source, tmp_path, local_git
):
    settings.args.repo = str(source)
    stage = tmp_path / "ai-workspace/app"
    stage.mkdir(parents=True)
    local_git(stage, "init", "--template=", "-b", "main")
    local_git(stage, "remote", "add", "origin", source)
    git.sync(settings, "app")
    assert local_git(stage, "rev-parse", "HEAD") == local_git(
        source, "rev-parse", "HEAD"
    )
    assert (stage / "file").read_text() == "base\n"
    assert local_git(stage, "status", "--porcelain") == ""
