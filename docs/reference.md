# CLI reference

Run `sbx-tools --help` or append `--help` to a command group or subcommand.

| Command | Purpose |
|---|---|
| install sbx [--dry-run] [--yes] | Install official Mac CLI via Homebrew |
| configure sbx [--dry-run] [--yes] | Apply recommended global settings, restart daemon |
| doctor | Report tool presence and settings |
| settings init [--destination PATH] | Write new TOML settings without overwrite |
| project init PROJECT [--repo PATH] [--provider NAME] [--refs PATH] [--profile NAME] | Local source -> stage -> VM -> T3/config |
| project sync PROJECT [--base BRANCH] | Fast-forward stage from authoritative source |
| project review PROJECT BRANCH [--base BRANCH] [--mode staged/branch/diff] [--editor COMMAND] [--no-editor] | Fetch committed work, store patch and metadata |
| review list | List saved reviews |
| review open PROJECT/ID [--repo PATH] [--mode MODE] [--editor COMMAND] [--no-editor] [--cleanup-on-exit] | Replay exact review in temporary shallow checkout |
| review remove PROJECT/ID [--yes] | Remove only the saved patch and JSON, not Git refs or any checkout |
| sandbox create NAME [--repo PATH] [--refs PATH] [--profile NAME] | Create clone-mode sandbox from existing stage or mountless guest |
| sandbox stop NAME [--yes] | Snapshot selected conversations, then stop |
| t3 install NAME [--version VERSION] | Provision T3, seed an unset workspace preference, and deploy guest lifecycle helpers |
| t3 start NAME [--port PORT] | Foreground loopback SSH tunnel |
| t3 stop NAME [--yes] | Stop managed T3 in a running sandbox; no snapshot or VM shutdown |
| config init [--destination PATH] [--starter-pack PATH] | Create new ai-config repo from packaged/custom template |
| config upgrade [--destination PATH] [--starter-pack PATH] | Add missing shared sandbox instruction/runbook files, no overwrite |
| config sync NAME [--profile PROFILE] [--yes] [--replace-managed] | Deploy committed config, refuse ordinary drift |
| config review NAME [--profile PROFILE] | Compare deployed config hashes and desired revision |

Global options precede groups: --settings-file, --config-root, --repo-root,
--workspace-root, --state-root, --reviews-root. The project group also accepts
--repo, --sandbox and --provider auto/generic/github/gitlab/bitbucket. The
provider controls metadata at init only, not the actual Git transfer algorithm.
Host-specific integration adapters are intentionally future work.

## Settings

Default file: ~/.config/sbx-tools/config.toml or SBX_TOOLS_SETTINGS.
```toml
[paths]
# Optional: configure your actual repository root. No default.
# repositories = "~/Projects"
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

[projects.demo]
repo = "~/Projects/demo"
provider = "gitlab"
base_branch = "main"
config_profile = "default"
# sandbox = "codex-demo"
# editor = ["code", "--new-window", "--wait"]
```

For source checkout resolution, CLI flags, environment, project settings, a
saved project record, then an explicitly configured global repository root
are considered in that order. An exact source path wins over a root within
each layer. No implicit repository root exists. The staging root defaults
to ~/ai-workspace; CLI/environment/project overrides take precedence over
a saved staging path, which takes precedence over the global default.
Other settings use CLI, environment, project, global, then defaults. Legacy
path environment variables SBX_REPO_ROOT, SBX_WORKSPACE_ROOT and AI_CONFIG_ROOT
continue to work. Additional env: SBX_TOOLS_SETTINGS, SBX_STATE_ROOT,
SBX_REVIEWS_ROOT, SBX_PROVIDER, SBX_BASE_BRANCH, SBX_PROJECT_REPO,
SBX_REVIEW_MODE, SBX_TOOLS_EDITOR, SBX_T3_VERSION. EDITOR is fallback if no
editor setting. Init records custom repo/staging/sandbox selection in a
host-only record under ~/.local/share/sbx-tools/projects; the recorded paths
are fallback for existing projects, not GitHub credentials.

## T3 workspace defaults

`project init`, `sandbox create` and `t3 install` seed the guest T3
environment before development begins. A fresh installation uses T3
0.1.18 by default. Set `--version` on `t3 install` or use `SBX_T3_VERSION`
to select the version for a new installation. Existing binaries are retained.
Provisioning requires a stable T3 version 0.1.18 or later whose settings listing
advertises both workspace preferences.

The installer seeds T3's native `defaultThreadEnvMode` preference to
`worktree` when the key is absent. It also defaults
`newWorktreesStartFromOrigin` to `false` when seeding the mode and the base
preference is absent. T3 then uses the selected local branch for the new
worktree. Run `project sync` and update the guest's local base before starting
a thread from a newer revision. T3 creates and manages the worktree and branch.

Use **Settings → Threads → New threads → Workspace** to change the environment
preference. The **Current checkout** choice sets local mode. T3 honors
repository and project overrides and an explicit
workspace selection for a conversation. Existing settings, including an
explicit local or inherited mode, are preserved. Completed project
initializations remain no-ops. To seed an unset preference in an existing
guest, stop T3 and run `t3 install NAME`.

Provisioning validates existing settings with the installed T3 release before
writing. Invalid settings or unavailable validation leave the original file
in place. If installation or preference deployment fails during
initialization, fix the reported guest error and rerun `project init` to resume.

See the [host smoke test](runbooks/t3-worktrees-smoke-test.md) for live
acceptance on disposable Docker Sandboxes.

## Migration

1. Install this CLI alongside old scripts using uv tool install .; do not
   uninstall the existing tools until live checks work.
2. Existing sandbox names, ai-staging remotes, state archive folders and
   committed config compatible with the third shell-script revision stay unchanged.
3. Configure your explicit authoritative repo path (or repository root),
   staging root and sandbox name if different from defaults. Run sbx-tools
   doctor, config review and project sync against an existing project. Reinstall guest helpers only if needed, with active tasks stopped.
4. Once satisfied, use the new commands. There is no automatic deletion
   of old host scripts and no VM recreation. Do not run old/new config
   or lifecycle commands concurrently.

## Review artifact example

```text
~/ai-reviews/demo/20261225T000000Z-12345678/
  review.patch
  review.json
```

Review JSON contains checkout_rev, base_tip, base_branch, target_branch,
target_rev, target_ref, target_tree, source_repo, patch_sha256 and the review
mode. Hash is integrity checking, not a signature or protection against
someone editing both files. Base and target commit availability are not
guaranteed across history rewriting or garbage collection; a staged review
only needs its base plus patch, while branch mode needs the target available.
Use --repo to select another local checkout holding the exact commit. No
network fetch from a hosting service, no automatic publishing or merge. User
retains authoritatively fetched ai-staging refs for manual branch review and
publishing.

## Operations and recovery

The toolkit intentionally asks before external installation and displays
the T3 installer. The --yes flag does not bypass those explicit confirmations. For Homebrew
installation it passes -y only to brew install; brew trust has no such option.
CLI status and warnings use Python logging on stderr. Diff mode emits raw
patch bytes on stdout (external programs may have their own output).
Temporary T3 install egress rules are removed in finally; interrupted or
failed cleanup requires host-side policy inspection. Do not give a guest
GitHub credentials or use a host-executed MCP. Check `sbx mcp ls` on the Mac.

If archive validation or transfer fails, the VM is retained; inspect the
partial backup. Verify that conversation recovery is actually possible before
deleting any VM. No automatic restore, auto-prune or crash-proof transaction
is implemented. A VM can modify its private copies; review reports ordinary
drift, not a malicious root attestation.

## Resumable project initialization

`project init` records its phase and sandbox ID in the existing private
project JSON record. Rerun the same command after cancelling or correcting
an error; a completed project is verified and left untouched. The initializer
never overwrites a conflicting repository, remote or VM, and does not
recreate a previously recorded VM that has disappeared. Records from the
pre-journal scaffold require explicit one-time confirmation of the verified
existing sandbox. Unregistered pre-journal partial resources require manual
inspection. A crash between a successful operation and checkpoint can cause
that operation's verification or safe provisioning to be repeated.

The inspect schema was verified against sbx v0.57.0 output from a real Mac;
unknown schemas or mounts are refused. Temporary installer allow rules added
by the current invocation are removed with sbx's --force cleanup option,
without a second confirmation prompt. Do not edit sandbox policy concurrently;
a hard crash can leave temporary rules that require manual inspection.
