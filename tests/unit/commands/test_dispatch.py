"""Check argument routing with real parsers and isolated service calls."""

import tomllib
from argparse import ArgumentError, Namespace
from unittest.mock import patch, sentinel

import pytest

from sbx_tools import cli
from sbx_tools.commands import review
from sbx_tools.commands import settings as settings_command
from sbx_tools.core.validation import Cancelled


@pytest.mark.parametrize(
    ("command", "service", "arguments"),
    [
        ("project init app --refs refs --yes", "git.init", ("app", "refs", True)),
        ("project sync app --base trunk", "git.sync", ("app", "trunk")),
        (
            "project review app work --base trunk --mode diff --no-editor",
            "review.make",
            ("app", "work", "trunk", "diff", True),
        ),
        (
            "sandbox create box --repo src --refs data --profile dev --yes",
            "lifecycle.create",
            ("box", "src", "data", "dev", True),
        ),
        ("sandbox stop box", "lifecycle.stop", ("box", False)),
        (
            "config init --destination dest --starter-pack pack",
            "configuration.init",
            ("dest", "pack"),
        ),
        ("config upgrade", "configuration.upgrade", (None, None)),
        (
            "t3 install box --version 1.2.3 --yes",
            "t3.install_t3",
            ("box", True, "1.2.3"),
        ),
        ("review list", "review.list_reviews", ()),
        (
            "review open app/id --mode branch --repo src --cleanup-on-exit",
            "review.open_review",
            ("app/id", "branch", "src", False, True),
        ),
    ],
    ids=[
        "init",
        "sync",
        "make-review",
        "create",
        "stop",
        "config-init",
        "upgrade",
        "install-t3",
        "list",
        "open",
    ],
)
def test_command_routes_settings_and_options_when_action_is_selected(
    settings, command, service, arguments
):
    with (
        patch.object(cli.Settings, "load", return_value=settings),
        patch(f"sbx_tools.services.{service}", autospec=True) as operation,
    ):
        assert cli.main(command.split()) == 0
    operation.assert_called_once_with(settings, *arguments)


@pytest.mark.parametrize(
    ("command", "service", "arguments"),
    [
        ("t3 start box --port 4321", "services.t3.start_t3", ("box", 4321)),
        ("t3 stop box --yes", "services.t3.stop_t3", ("box", True)),
        ("install sbx --dry-run", "commands.install.install_sbx", (True, False)),
        ("configure sbx --yes", "commands.install.configure_sbx", (False, True)),
    ],
    ids=["start", "stop", "install", "configure"],
)
def test_command_forwards_flags_when_invoked(settings, command, service, arguments):
    with patch(f"sbx_tools.{service}", autospec=True) as operation:
        assert cli.main(command.split()) == 0
    operation.assert_called_once_with(*arguments)


@pytest.mark.parametrize(
    ("command", "dry_review", "replace", "yes"),
    [
        ("review box", True, False, False),
        ("sync box", False, False, False),
        ("sync box --replace-managed --yes", False, True, True),
    ],
    ids=["review", "safe-sync", "explicit-replacement"],
)
def test_config_routes_deployment_permissions_when_mode_selected(
    command, dry_review, replace, yes
):
    args = cli.parser().parse_args(["config", *command.split(), "--profile", "demo"])
    with patch.object(cli.config.configuration, "sync", autospec=True) as sync:
        cli.config.dispatch(args, sentinel.settings)
    sync.assert_called_once_with(
        settings=sentinel.settings,
        sandbox="box",
        profile="demo",
        review=dry_review,
        force=replace,
        yes=yes,
    )


def test_remove_returns_success_when_service_completes(settings):
    with patch.object(review.review, "remove", autospec=True) as remove:
        status = cli.main(["review", "remove", "app/id", "--yes"])

    assert status == 0
    remove.assert_called_once()
    loaded, identifier, approved = remove.call_args.args
    assert loaded.reviews == settings.reviews
    assert (identifier, approved) == ("app/id", True)


def test_remove_propagates_cancellation_when_service_declines():
    args = cli.parser().parse_args(["review", "remove", "app/id"])
    with (
        patch.object(
            review.review, "remove", autospec=True, side_effect=Cancelled("Cancelled")
        ) as remove,
        pytest.raises(Cancelled, match="^Cancelled$"),
    ):
        review.dispatch(args, sentinel.settings)
    remove.assert_called_once_with(sentinel.settings, "app/id", False)


@pytest.mark.parametrize(
    "group", ["project", "sandbox", "t3", "config", "review", "settings"]
)
def test_dispatch_rejects_unknown_action_when_called_directly(group):
    args = Namespace(action="unknown")
    with pytest.raises(ArgumentError, match="Invalid action: .* unknown$"):
        if group == "settings":
            settings_command.dispatch(args)
        else:
            cli.COMMAND_GROUPS[group].dispatch(args, sentinel.settings)


def test_settings_init_uses_destination_when_other_paths_are_configured(
    tmp_path, monkeypatch
):
    target = tmp_path / "nested/settings.toml"
    other = tmp_path / "other"
    monkeypatch.setenv("SBX_TOOLS_SETTINGS", str(other))
    args = Namespace(action="init", destination=str(target), settings_file=str(other))
    settings_command.dispatch(args)
    assert tomllib.loads(target.read_text())["defaults"] == {
        "provider": "auto",
        "base_branch": "main",
    }
    assert not other.exists()
    target.write_text("custom = true")
    with pytest.raises(FileExistsError) as exc:
        settings_command.dispatch(args)
    assert exc.value.filename == str(target)
    assert target.read_text() == "custom = true"
