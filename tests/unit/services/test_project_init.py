"""Recovery checkpoints for project initialization with a simulated VM."""

import fcntl
import json
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import pytest

from sbx_tools.core.validation import Cancelled, ToolError
from sbx_tools.services import git, lifecycle, sbx, t3


@pytest.fixture
def project(settings, source, tmp_path):
    settings.args.repo = str(source)
    settings.args.profile = "dev"
    listing = Mock(return_value="")
    capture = git.capture

    def capture_local(*args, **kwargs):
        if args[0] == "git":
            return capture(*args, **kwargs)
        assert args == ("sbx", "ls", "-q")
        return listing()

    with (
        patch.object(git, "capture", capture_local),
        patch.object(lifecycle, "create_vm", autospec=True) as create,
        patch.object(
            sbx, "inspect_project", autospec=True, return_value="vm-id"
        ) as inspect,
        patch.object(sbx, "start", autospec=True) as start,
        patch.object(t3, "install_t3", autospec=True) as install,
        patch.object(lifecycle, "deploy_config", autospec=True) as deploy,
    ):
        yield SimpleNamespace(
            listing=listing,
            create=create,
            inspect=inspect,
            start=start,
            install=install,
            deploy=deploy,
            record=settings.records / "app.json",
            stage=tmp_path / "ai-workspace/app",
        )


def test_init_revalidates_without_reprovisioning_when_complete(
    settings, project, source, tmp_path
):
    refs = tmp_path / "refs"
    refs.mkdir()
    git.init(settings, "app", refs, yes=True)
    expected = {
        "repo": str(source),
        "stage": str(project.stage),
        "sandbox": "codex-app",
        "provider": "generic",
        "refs": str(refs),
        "profile": "dev",
        "phase": "complete",
        "sandbox_id": "vm-id",
    }
    assert json.loads(project.record.read_text()) == expected
    project.listing.return_value = "codex-app\n"
    settings.args.profile = None
    with patch.object(git, "save_project_record", autospec=True) as save:
        git.init(settings, "app", yes=True)
    save.assert_not_called()
    project.create.assert_called_once_with("codex-app", project.stage, str(refs))
    assert project.inspect.call_args_list == [
        call("codex-app", project.stage, str(refs)),
        call("codex-app", project.stage, str(refs), "vm-id"),
    ]
    project.install.assert_called_once_with(settings, "codex-app", yes=True)
    project.deploy.assert_called_once_with(settings, "codex-app", "dev", True)
    project.start.assert_not_called()


@pytest.mark.parametrize(
    ("step", "phase"),
    [("create", "staging_ready"), ("install", "sandbox_ready"), ("deploy", "t3_ready")],
)
def test_init_resumes_after_last_checkpoint_when_interrupted(
    settings, project, step, phase
):
    operation = getattr(project, step)
    operation.side_effect = Cancelled("Cancelled")
    with pytest.raises(Cancelled, match="^Cancelled$"):
        git.init(settings, "app")
    record = json.loads(project.record.read_text())
    assert record["phase"] == phase
    assert record["sandbox_id"] == (None if step == "create" else "vm-id")
    if step != "deploy":
        project.deploy.assert_not_called()
    if step != "create":
        project.listing.return_value = "codex-app"
    operation.side_effect = None

    git.init(settings, "app")
    assert json.loads(project.record.read_text())["phase"] == "complete"
    assert project.create.call_count == (2 if step == "create" else 1)
    assert project.install.call_count == (2 if step == "install" else 1)
    assert project.deploy.call_count == (2 if step == "deploy" else 1)
    assert project.start.call_count == (1 if step == "deploy" else 0)


def test_init_refuses_to_adopt_unregistered_vm_when_name_taken(settings, project):
    project.listing.return_value = "codex-app"
    with pytest.raises(ToolError, match="Unregistered sandbox exists"):
        git.init(settings, "app", yes=True)
    assert not project.record.exists()
    assert not project.stage.exists()
    project.create.assert_not_called()
    project.install.assert_not_called()


@pytest.mark.parametrize(
    "condition,reason",
    [
        ("missing", "Previously created sandbox is missing"),
        ("mapping", "Project mapping changed"),
        ("profile", "Configuration profile differs"),
        ("provider", "Provider differs"),
        ("refs", "Reference mount differs"),
        ("phase", "Unknown project initialization checkpoint"),
        ("identity", "checkpoint lacks a sandbox ID"),
    ],
)
def test_init_preserves_journal_when_reuse_unsafe(
    settings, project, tmp_path, condition, reason
):
    git.init(settings, "app")
    project.listing.return_value = "codex-app"
    refs = None
    if condition == "missing":
        project.listing.return_value = ""
    elif condition == "mapping":
        settings.args.sandbox = "different"
    elif condition == "profile":
        settings.args.profile = "different"
    elif condition == "provider":
        settings.args.provider = "github"
    elif condition == "refs":
        refs = tmp_path
    else:
        record = json.loads(project.record.read_text())
        record.update(
            {"phase": "other"} if condition == "phase" else {"sandbox_id": None}
        )
        project.record.write_text(json.dumps(record))
    previous = project.record.read_bytes()
    with pytest.raises(ToolError, match=reason):
        git.init(settings, "app", refs=refs, yes=True)
    assert project.record.read_bytes() == previous
    project.create.assert_called_once()
    project.install.assert_called_once()
    project.deploy.assert_called_once()
    project.start.assert_not_called()


def test_init_requires_explicit_reuse_when_legacy_record_lacks_id(
    settings, project, source
):
    git.prepare_staging(source, project.stage, "planned")
    settings.records.mkdir(parents=True)
    legacy = {
        "repo": str(source),
        "stage": str(project.stage),
        "sandbox": "codex-app",
        "provider": "generic",
    }
    project.record.write_text(json.dumps(legacy))
    project.listing.return_value = "codex-app"
    with (
        patch("builtins.input", return_value="no") as prompt,
        pytest.raises(Cancelled, match="^Cancelled$"),
    ):
        git.init(settings, "app", yes=True)
    project.inspect.assert_called_once_with("codex-app", project.stage, None, None)
    prompt.assert_called_once_with(
        "Reuse verified sandbox codex-app (ID vm-id) for this project? [y/N] "
    )
    assert json.loads(project.record.read_text()) == legacy
    project.install.assert_not_called()
    project.deploy.assert_not_called()

    with patch("builtins.input", return_value="yes"):
        git.init(settings, "app", yes=True)
    project.create.assert_not_called()
    updated = json.loads(project.record.read_text())
    assert updated["phase"] == "complete"
    assert updated["sandbox_id"] == "vm-id"


def test_init_does_not_begin_when_another_initializer_holds_lock(settings, project):
    settings.records.mkdir(parents=True)
    with (settings.records / "app.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(ToolError, match="Another initializer is running for app"):
            git.init(settings, "app")
    project.listing.assert_not_called()
    assert not project.record.exists()
