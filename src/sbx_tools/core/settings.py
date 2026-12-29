"""Read TOML; resolve CLI > environment > project > global > defaults."""

from __future__ import annotations

import os
import shlex
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .validation import require, validate_project_name


@dataclass
class Settings:
    """Host settings and parsed CLI arguments, resolved without mutating TOML."""

    raw: dict
    file: Path
    args: object

    @classmethod
    def load(cls, args):
        """Read the TOML settings file, or use empty defaults when no implicit file exists."""
        path = Path(
            args.settings_file
            or os.environ.get(
                "SBX_TOOLS_SETTINGS", str(Path.home() / ".config/sbx-tools/config.toml")
            )
        ).expanduser()
        if args.settings_file or os.environ.get("SBX_TOOLS_SETTINGS"):
            require(path.is_file(), f"Settings file not found: {path}")

        return cls(tomllib.loads(path.read_text()) if path.exists() else {}, path, args)

    def project(self, project):
        """Return a project's configuration mapping, validating its name and shape."""
        if project is None:
            return {}

        validate_project_name(project)
        value = self.raw.get("projects", {}).get(project, {})
        require(isinstance(value, dict), f"Invalid project configuration: {project}")
        return value

    def get(
        self, key, default, *, project=None, section="defaults", env=None, arg=None
    ):
        """Resolve a setting in CLI, environment, project, global section, default order."""
        explicit = getattr(self.args, arg or key, None)
        if explicit is not None:
            return explicit

        if env and env in os.environ:
            return os.environ[env]

        project_settings = self.project(project)
        if key in project_settings:
            return project_settings[key]

        return self.raw.get(section, {}).get(key, default)

    def path(self, key, default, *, project=None, env=None, arg=None):
        """Resolve a path setting, expand the home directory and return an absolute path."""
        return (
            Path(
                self.get(
                    key,
                    str(Path.home() / default),
                    project=project,
                    section="paths",
                    env=env,
                    arg=arg,
                )
            )
            .expanduser()
            .absolute()
        )

    @property
    def config_root(self):
        """Host repository that contains instructions, skills, profiles and MCP definitions."""
        return self.path(
            "ai_config", "ai-config", env="AI_CONFIG_ROOT", arg="config_root"
        )

    @property
    def state(self):
        """Host destination for per-sandbox conversation snapshots."""
        return self.path("state", "ai-state", env="SBX_STATE_ROOT", arg="state_root")

    @property
    def reviews(self):
        """Host destination for persistent review patch and JSON pairs."""
        return self.path(
            "reviews", "ai-reviews", env="SBX_REVIEWS_ROOT", arg="reviews_root"
        )

    @property
    def records(self):
        """Host-only directory containing the local project-to-repository mappings."""
        return Path.home() / ".local/share/sbx-tools/projects"

    def editor(self, project=None):
        """Resolve an editor command as an argument vector; never interpolate it into a shell."""
        default = os.environ.get("EDITOR") or ["code", "--new-window", "--wait"]
        editor_command = self.get(
            "editor", default, section="review", project=project, env="SBX_TOOLS_EDITOR"
        )
        if isinstance(editor_command, str):
            editor_command = shlex.split(editor_command)

        require(
            isinstance(editor_command, list)
            and bool(editor_command)
            and all(
                isinstance(argument, str) and argument for argument in editor_command
            ),
            "Editor must be an executable/argument array",
        )
        return editor_command

    def profile(self, sandbox, requested=None):
        """Select an explicit config profile or the setting associated with the sandbox name."""
        if requested is not None:
            return requested

        project = self.project(sandbox.removeprefix("codex-").removeprefix("claude-"))
        return project.get("config_profile")


EXAMPLE_SETTINGS = """# sbx-tools settings; no credentials
[paths]
# repositories = "/absolute/path/to/your/repositories"
workspace = "~/ai-workspace"
state = "~/ai-state"
ai_config = "~/ai-config"
reviews = "~/ai-reviews"

[defaults]
provider = "auto"
base_branch = "main"

[review]
mode = "staged"
editor = ["code", "--new-window", "--wait"]

[providers.github]
hostname = "github.com"

[providers.gitlab]
hostname = "gitlab.com"

[providers.bitbucket]
hostname = "bitbucket.org"
"""
