"""Patch integrity, disposable checkout replay and deletion safeguards."""

import hashlib
import json
import os
import stat
import tempfile
from unittest.mock import patch

import pytest

from sbx_tools.core.validation import Cancelled, ToolError
from sbx_tools.services import review


@pytest.fixture
def revisions(source, local_git):
    base = local_git(source, "rev-parse", "HEAD")
    local_git(source, "switch", "-c", "task")
    (source / "file").write_bytes(b"binary\0change\xff")
    local_git(source, "commit", "-am", "Work")
    target = local_git(source, "rev-parse", "HEAD")
    local_git(source, "switch", "main")
    (source / "file").write_text("advanced base")
    local_git(source, "commit", "-am", "Advance")
    tip = local_git(source, "rev-parse", "HEAD")
    with patch.object(
        review.git,
        "fetch_review",
        autospec=True,
        return_value=(
            source,
            "box",
            "main",
            tip,
            base,
            "task",
            target,
            "refs/remotes/ai-staging/task",
        ),
    ):
        yield base, target, tip


@pytest.fixture
def saved(settings, revisions, monkeypatch, tmp_path):
    # Restrict retained checkouts to pytest's temporary directory.
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return review.make(settings, "app", "task", no_editor=True)


def test_make_persists_exact_patch_and_metadata_when_diff_selected(
    settings, source, revisions, local_git, capsysbinary
):
    base, target, tip = revisions
    identifier = review.make(settings, "app", "task", mode="diff")
    path = settings.reviews / identifier
    assert {p.name for p in path.iterdir()} == {"review.json", "review.patch"}
    assert stat.S_IMODE(path.stat().st_mode) == 0o700
    metadata = json.loads((path / "review.json").read_text())
    data = (path / "review.patch").read_bytes()
    assert capsysbinary.readouterr().out == data
    assert b"GIT binary patch" in data
    assert metadata["schema"] == 1 and metadata["id"] == identifier
    assert metadata["checkout_rev"] == base
    assert metadata["target_rev"] == target
    assert metadata["target_tree"] == local_git(source, "rev-parse", "task^{tree}")
    assert metadata["base_tip"] == tip
    assert metadata["patch_sha256"] == hashlib.sha256(data).hexdigest()
    assert metadata["mode"] == "diff"
    assert metadata["target_branch"] == "task"
    assert metadata["source_repo"] == str(source)


@pytest.mark.parametrize("mode", ["staged", "branch"])
def test_replay_leaves_source_untouched_when_opened_without_editor(
    settings, source, saved, revisions, local_git, mode
):
    base, target, tip = revisions
    (source / "file").write_text("index edits")
    local_git(source, "add", "file")
    index = local_git(source, "write-tree")
    (source / "file").write_text("unsaved edits")
    checkout = review.open_review(settings, saved, mode=mode, no_editor=True)
    assert checkout != source
    assert local_git(checkout, "rev-parse", "--is-shallow-repository") == "true"
    assert local_git(checkout, "rev-parse", "HEAD") == (
        base if mode == "staged" else target
    )
    assert local_git(checkout, "remote") == ""
    assert local_git(checkout, "diff", "--cached", "--name-only") == (
        "file" if mode == "staged" else ""
    )
    assert local_git(checkout, "write-tree") == local_git(
        source, "rev-parse", "task^{tree}"
    )
    assert (checkout / "file").read_bytes() == b"binary\0change\xff"
    assert local_git(source, "rev-parse", "HEAD") == tip
    assert local_git(source, "branch", "--show-current") == "main"
    assert local_git(source, "write-tree") == index
    assert (source / "file").read_text() == "unsaved edits"


def test_open_emits_raw_bytes_without_checkout_when_diff_requested(
    settings, saved, capsysbinary
):
    data = (settings.reviews / saved / "review.patch").read_bytes()
    with patch.object(review, "run", autospec=True) as run:
        assert review.open_review(settings, saved, mode="diff") is None
    run.assert_not_called()
    assert capsysbinary.readouterr().out == data


@pytest.mark.parametrize("cleanup", [True, False], ids=["remove", "retain"])
def test_replay_honors_cleanup_choice_when_editor_exits(settings, saved, cleanup):
    settings.raw = {"review": {"editor": "example-editor --wait"}}
    original = review.run
    opened = []

    def run(*args, **kwargs):
        if args[0] == "git":
            return original(*args, **kwargs)
        assert args[:2] == ("example-editor", "--wait")
        opened.append(args[2])
        assert os.path.isdir(args[2])

    with patch.object(review, "run", side_effect=run):
        checkout = review.open_review(settings, saved, cleanup=cleanup)
    assert len(opened) == 1
    if cleanup:
        assert checkout is None
        assert not os.path.exists(opened[0])
    else:
        assert str(checkout) == opened[0]
        assert checkout.is_dir()
    assert (settings.reviews / saved / "review.patch").is_file()


def test_make_opens_new_review_when_editor_enabled(settings, revisions):
    with patch.object(review, "open_review", autospec=True) as open_review:
        identifier = review.make(settings, "app", "task", mode="branch")
    open_review.assert_called_once_with(settings, identifier, mode="branch")
    metadata, _ = review.load(settings, identifier)
    assert metadata["target_rev"] == revisions[1]


def test_replay_removes_checkout_without_launching_editor_when_tree_differs(
    settings, saved, tmp_path
):
    path = settings.reviews / saved / "review.json"
    metadata = json.loads(path.read_text())
    metadata["target_tree"] = "0" * 40
    path.write_text(json.dumps(metadata))
    with (
        patch.object(settings, "editor") as editor,
        pytest.raises(ToolError, match="index differs from recorded target tree"),
    ):
        review.open_review(settings, saved)
    editor.assert_not_called()
    assert not list(tmp_path.glob("sbx-review-*"))
    assert path.is_file()


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("schema", 2, "Invalid review metadata"),
        ("id", "wrong/id", "Invalid review metadata"),
        ("checkout_rev", "--invalid", "Invalid full Git object ID"),
        ("target_rev", "abc", "Invalid full Git object ID"),
        ("target_tree", None, "Invalid full Git object ID"),
        ("base_tip", "x" * 40, "Invalid full Git object ID"),
        ("project", "other", "Review project mismatch"),
    ],
)
def test_replay_never_runs_git_when_metadata_invalid(
    settings, saved, field, value, reason
):
    path = settings.reviews / saved / "review.json"
    metadata = json.loads(path.read_text())
    metadata[field] = value
    path.write_text(json.dumps(metadata))
    with patch.object(review, "run") as run, pytest.raises(ToolError, match=reason):
        review.open_review(settings, saved)
    run.assert_not_called()


def test_review_refuses_replay_and_removal_when_patch_changed(settings, saved):
    path = settings.reviews / saved / "review.patch"
    path.write_bytes(b"modified")
    with pytest.raises(ToolError, match="Patch hash mismatch"):
        review.open_review(settings, saved, mode="diff")
    with pytest.raises(ToolError, match="Patch hash mismatch"):
        review.remove(settings, saved, yes=True)
    assert path.read_bytes() == b"modified"


def test_list_includes_valid_entries_when_another_review_unreadable(
    settings, saved, revisions, caplog
):
    caplog.set_level("INFO")
    (settings.reviews / "app/broken").mkdir()
    (settings.reviews / "app/alias").symlink_to(settings.reviews / saved)
    review.list_reviews(settings)
    assert f"{saved}  task  {revisions[1][:12]}  staged" in caplog.messages
    assert "app/broken: unreadable" in caplog.text
    assert "app/alias" not in caplog.text


def test_list_creates_nothing_when_root_absent(settings, caplog):
    caplog.set_level("INFO")
    review.list_reviews(settings)
    assert caplog.messages == ["No saved reviews"]
    assert not settings.reviews.exists()


def test_remove_deletes_only_selected_review_when_confirmed(
    settings, saved, source, local_git
):
    other = review.make(settings, "app", "task", no_editor=True)
    refs = local_git(source, "show-ref")
    review.remove(settings, saved, yes=True)
    assert not (settings.reviews / saved).exists()
    assert (settings.reviews / other / "review.patch").is_file()
    assert local_git(source, "show-ref") == refs


@pytest.mark.parametrize("reason", ["refusal", "extra", "symlink"])
def test_remove_keeps_files_when_not_authorized(settings, saved, reason):
    root = settings.reviews / saved
    expected = Cancelled
    message = "Cancelled"
    if reason == "extra":
        (root / "notes").write_text("keep")
        expected, message = ToolError, "Unexpected artifacts"
    elif reason == "symlink":
        data = root / "review.patch"
        original = root.parent / "original"
        data.rename(original)
        data.symlink_to(original)
        expected, message = ToolError, "Missing or unsafe review file"
    before = {p.name: p.read_bytes() for p in root.iterdir()}
    with (
        patch("builtins.input", return_value="no") as prompt,
        pytest.raises(expected, match=message),
    ):
        review.remove(settings, saved)
    assert prompt.call_count == (1 if reason == "refusal" else 0)
    assert {p.name: p.read_bytes() for p in root.iterdir()} == before


def test_git_environment_drops_ambient_overrides_when_preparing_replay(monkeypatch):
    monkeypatch.setenv("GIT_DIR", "/other")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/other/settings")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "ssh")
    env = review.clean_git_env()
    assert {k: v for k, v in env.items() if k.startswith("GIT_")} == {
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ALLOW_PROTOCOL": "file",
    }
