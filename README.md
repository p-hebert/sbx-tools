# sbx-tools

**Keep your AI coding environment portable, inspectable and separate from your
trusted development machine.**

sbx-tools is a host-controlled command-line toolkit for running coding agents
inside local Docker Sandboxes. It coordinates sandbox creation, an optional
T3 Code browser interface, Git transfer, agent configuration and private
conversation backups. You retain the authoritative repositories and the
decision to integrate or publish changes.

This project is for developers who want the convenience of Codex (and,
where installed, Claude) without routinely granting a coding agent direct
write access to their home directory, Git hosting credentials or primary
checkout. It is a local-first workflow, not an AI provider or a new
virtualization technology.

## Why use this instead of running an agent on the host?

| Goal | What the toolkit provides |
|---|---|
| Bound access | Local Docker microVMs with clone-mode project workspaces; optional explicitly selected read-only reference directories. |
| Human-controlled Git | Agents work and commit privately; the host fetches committed changes and prepares reviews. No automatic push, merge or pull request. |
| Portable configuration | Own your versioned instructions, skills, profiles and MCP definitions independently of agent installations and project repos. |
| Durable conversation history | Copy selected agent and T3 state to host-only per-sandbox archives before stopping the VM. |
| Provider independence | Generic Git operations work with any provider or local-only repositories; configuration supports native Codex and Claude conventions. |
| Inspectable tooling | A small Python CLI with no third-party runtime dependencies, explicit subprocess commands, packaged readable guest helpers and documented architecture decisions. |

These conveniences do not replace the actual security boundary. Docker
Sandboxes and its network/filesystem policy enforce isolation. sbx-tools
orchestrates that boundary; it does not guarantee that the runtime,
dependencies or model provider are secure. A guest can read the files
you deliberately make available and send data to allowed destinations.
Cloud model inference is not private local inference.

## Design principles

- **Sovereignty:** source code, configuration and saved conversations remain
  user-owned files; changing tools should not mean abandoning them.
- **Least privilege:** no shared writable configuration or conversation
  directory, no automated Git hosting authentication, no implicit host
  MCP registration, and no SSH-agent forwarding in the recommended setup.
- **Explicit consent:** show what is about to change, request approval for
  installation and policy-affecting operations, and never publish code
  without human intervention.
- **Portability:** do not assume a Git host, project location or specific
  editor. Keep provider-specific configuration at the boundary.
- **Fail closed where practical:** refuse unknown managed-file collisions,
  dirty staging worktrees, diverged refs and invalid review artifacts rather
  than overwrite them. Failed backup validation does not stop the VM.
- **Maintainability:** standard-library-first, readable code, documented
  assumptions, and architecture decision records (ADRs).
  See [architecture](docs/architecture.md), [security](docs/security.md) and
  [decisions](docs/decisions/).

## Where your data lives

The following are host-side locations. You can override the toolkit-managed
roots with settings, environment variables or global CLI flags. The location
of your authoritative repositories must be supplied; it has **no default**.

| Location | Purpose | Guest access |
|---|---|---|
| Your chosen Git checkout | Authoritative source; remote credentials and publishing remain on the host. | Not mounted by sbx-tools. |
| `~/ai-workspace/PROJECT` | Local staging clone, connected to the authoritative checkout via local Git remotes. | Read-only source in clone mode; agent works in its own private clone. |
| `~/ai-config/` | User-owned Git repo containing skills, instructions, profiles and MCP definitions. | Only a selected compiled payload from committed HEAD is sent to the guest. |
| `~/ai-state/SANDBOX/` | Timestamped conversation snapshots (tar.gz plus metadata and contents inventory). | Host-only; guest streams an archive on request, not a shared write mount. |
| `~/ai-reviews/PROJECT/ID/` | Persistent patch and JSON metadata for an agent's committed changes. | Host-only; reviews open in disposable shallow checkouts. |
| `~/.config/sbx-tools/config.toml` | CLI settings and project overrides. | Host-only. |
| `~/.local/share/sbx-tools/projects/` | Saved local repo/staging/sandbox mappings from project init. | Host-only. |

```text
Trusted host                          Docker Sandbox (untrusted guest)
-------------                         --------------------------------
authoritative Git <--> staging Git --> private project clone
                       (local refs)    (agent commits task branches)
ai-config (Git HEAD)  -------------> selected instructions/skills/MCP
ai-reviews <--- fetched refs          no hosting credentials injected
ai-state  <------------------------- selected state archive on stop
browser UI <------------------------ loopback SSH tunnel to guest T3
```

Staging separates the primary checkout from the agent workspace. It is not a
secret-scrubbing service: Git history and any files available to the guest
can contain sensitive information. Validate what is attached before starting
a sandbox. Archives and review artifacts can also contain private data; keep
them out of public Git repositories and secure your host storage.

## Installation and initial setup

The initial implementation targets Apple Silicon macOS (macOS 14+) with
local Linux Codex sandboxes. Host prerequisites are Git, SSH, uv (which can
manage Python 3.11+) and Homebrew for automatic sbx installation. Docker
Sandboxes uses the standalone sbx CLI; consult the
[official installation guide](https://docs.docker.com/sandboxes-cli/install/)
for supported platforms and account setup.

From a clone of this repository:

```bash
uv sync --locked
uv run sbx-tools --help
uv tool install .
sbx-tools doctor
```

Inspect the proposed installation and configuration first:

```bash
sbx-tools install sbx --dry-run
sbx-tools install sbx
sbx-tools configure sbx --dry-run
# After finishing active sandbox work and reviewing the settings:
sbx-tools configure sbx
```

Installation retains an existing sbx binary. The installer explicitly trusts
Docker's Homebrew tap; `--yes` also passes `-y` to Homebrew install to skip
its dependency confirmation. There is no automatic Docker login. Run
`sbx login` manually if needed. Configuration alters global sbx settings
and restarts its daemon, so it can affect other sandboxes.

Use `uv run sbx-tools` from a development checkout; use the installed CLI
for routine operations. No separate host shell script installation is required.

### Configure your folders

```bash
sbx-tools settings init
# Edit ~/.config/sbx-tools/config.toml
```

For example, choose a repository root explicitly:

```toml
[paths]
repositories = "~/Projects"
workspace = "~/ai-workspace"
ai_config = "~/ai-config"
state = "~/ai-state"
reviews = "~/ai-reviews"
```

Or specify an individual source checkout in a project command with
`--repo /path/to/project`, or with a project entry in the TOML settings:

```toml
[projects.demo]
repo = "~/somewhere/demo"
base_branch = "main"
provider = "generic"
```

A project initialized by the CLI retains its resolved location in a
host-only record. Explicit CLI, environment and project settings override
that record; the optional global repository root is a fallback. Without
any source mapping the command refuses to proceed. No Git hosting account
or remote URL is needed.

Global flags precede the command group, for example:

```bash
sbx-tools --repo-root ~/Projects project sync demo
sbx-tools --config-root ~/custom-config config review codex-demo
```

See [CLI reference](docs/reference.md) for the complete settings precedence.

### Create your agent configuration

```bash
sbx-tools config init
# Or use your own local starter:
# sbx-tools config init --starter-pack ~/templates/ai-config --destination ~/custom-config
git -C ~/ai-config status
git -C ~/ai-config add .
git -C ~/ai-config commit -m "Initialize agent configuration"
```

Review the starter before committing. It contains:

- `instructions/`: shared and provider-specific instruction fragments and
  on-demand sandbox runbooks.
- `skills/`: common, Codex-specific and Claude-specific skill directories.
- `profiles/`: JSON selections of instructions, skills and MCP servers.
- `mcp/`: a registry of server definitions and optional committed server
  sources. Default selections contain no MCP servers.

You own the configuration repository. Keep secrets outside it; a private
Git hosting repository may be useful for synchronization, but is not required.
The compiler reads **committed HEAD**, selects the specified profile (or
sandbox-name profile, then default), builds provider files and hashes them.
It sends only the compiled payload to the sandbox; the guest checks hashes,
detects ordinary drift and updates managed resources. Codex receives
`AGENTS.override.md` rather than deleting Docker's default guidance;
Claude uses a managed block in its instruction file.

Config is intended for lightweight text and source, not datasets or binaries.
The compiler accepts up to 32 MiB of committed ordinary file contents and
40 MiB of compiled file contents including the manifest (shared skills can
be duplicated for providers). These are conservative, fixed resource
budgets—not a model context limit or a security guarantee. Large repositories
should keep assets outside ai-config.

```bash
sbx-tools config review codex-demo
sbx-tools config sync codex-demo
```

Use those commands for an existing sandbox after stopping agent sessions
and T3 before apply (use `sbx-tools t3 stop codex-demo`). The guest does not
automatically register host MCP servers or grant additional network access.

## Typical project workflow

### 1. Create a sandbox from a local checkout

Start with a clean, committed source repository.

```bash
sbx-tools project init demo --repo ~/Projects/demo --provider generic
sbx-tools t3 start codex-demo --port 3774
```

Initialization creates a staging clone, adds the host-local `ai-staging`
remote, creates the sandbox in clone mode, provisions T3 and synchronizes
committed configuration if present. T3's upstream installation script is
displayed and requires explicit confirmation before execution in the VM; its temporary
network allowances are removed afterwards. The SSH tunnel remains foreground
and listens on host loopback only. Open the displayed local URL in a browser.

Register or select the sandbox's private clone in T3. New conversations
default to T3-managed Git worktrees, each with its own branch and index.
Select the local workspace for a conversation when you need the primary
checkout. T3 project defaults and repository overrides still apply.
To change the environment default, open **Settings → Threads → New threads
→ Workspace** in T3. Choose **Current checkout** to default to local mode.
Reinstalling the guest helpers preserves your choice.

If initialization is interrupted or declined, rerun the same `project init`
command. A private host-side project journal checkpoints staging, VM creation,
T3 provisioning and configuration deployment. Invalid confirmation input is
reprompted; an explicit no or empty answer cancels safely. A completed project
is a no-op on rerun. Existing resources must match the recorded mapping,
sandbox ID and expected read-only host mounts; conflicts are refused rather
than deleted or replaced. Older project records without a sandbox ID require
one-time explicit confirmation after the VM mount checks. To change an
initialized project's configuration, use `config sync`, not `project init`.


To use a different Git provider, specify `github`, `gitlab`, `bitbucket`,
`generic` or `auto`. This only affects metadata (including custom provider
hostnames); all transfer uses native Git. Claude CLI must be installed
and authenticated in the guest separately if desired.

### 2. Synchronize your source and review agent work

```bash
sbx-tools project sync demo
```

In the guest's primary checkout, check out the base branch and update it.
Use your project's base branch in place of `main` if it differs.

```bash
git fetch origin
git merge --ff-only origin/main
```

Start a T3 conversation from the updated local branch and commit in its
worktree. Review the committed task branch from the Mac.

```bash
sbx-tools project review demo feat/task --mode staged
sbx-tools review list
sbx-tools review open demo/REVIEW_ID
```

Sync fast-forwards staging from the authoritative base branch. New T3
worktrees start from the selected local branch by default. Review fetches
the committed task ref through staging and persists a
binary-capable `review.patch` and `review.json` with the exact base/target
revisions, target tree and patch digest.

Staged mode fetches the recorded merge-base commit into an independent
depth-one checkout, applies the patch to its index/worktree, and verifies
the resulting tree matches the target commit. The authoritative index is
not modified. Branch mode opens a shallow checkout of the target commit;
diff mode writes raw patch bytes to stdout, with diagnostics on stderr.

The original base commit must remain locally available for staged replay.
The patch is not a complete copy of the repository. Review-generated files
are untrusted: open them in an editor's restricted workspace mode; do not
execute tasks or scripts on the Mac. After inspection, you decide whether
to integrate and publish from the authoritative checkout.

### 3. Choose your editor

In the TOML settings, an editor command can be an array of strings. The
first element is the executable, each subsequent element is a separate
argument. sbx-tools appends the disposable checkout path automatically.

```toml
[review]
mode = "staged"
editor = ["code", "--new-window", "--wait"]
```

This opens VS Code's native Source Control view with changes staged; GitLens
is not required. For another editor, use an installed executable and its
appropriate arguments. A one-off override is also possible:

```bash
sbx-tools review open demo/REVIEW_ID --editor "code --wait"
sbx-tools review open demo/REVIEW_ID --no-editor
```

The temporary checkout is retained by default. Use `--cleanup-on-exit` only
with an editor that waits until the user closes it.

### 4. Stop T3, or stop the sandbox and back up conversations

To stop only the managed T3 server (for example, before rerunning interrupted
initialization or applying configuration), finish active agent turns and run:

```bash
sbx-tools t3 stop codex-demo
```

This invokes the existing guest stop helper. It leaves the VM running and
does not copy conversation history to the host. Use `--yes` to waive the
routine confirmation. To snapshot conversations and stop the VM instead:

```bash
sbx-tools sandbox stop codex-demo
sbx-tools t3 start codex-demo --port 3774
```

Stop finishes managed T3, checks for obvious active agent processes,
takes the guest lifecycle lock, and streams selected Codex/Claude/T3
state into a private host snapshot. The host validates gzip and tar
readability before stopping the sandbox. This is not a complete VM backup:
uncommitted source changes are not included, archive integrity is not
authenticity, backups are not encrypted, and restore is currently manual.
The sandbox itself normally retains private state across stop/start.

## Migrating from the shell-script prototype

The previous shell-script bundles had numbered revisions; “v3” referred to
their third configuration convention (shared sandbox instructions, runbooks
and Codex override), **not** a project type or the Python CLI version.
Existing sandbox names, staging remotes, conversation archive paths and
compatible committed config can be retained. To add missing instructions
and runbooks, use `sbx-tools config upgrade`, review and commit.
If needed, re-provision guest lifecycle helpers with
`sbx-tools t3 install codex-demo` while agent sessions are stopped.

For an existing project without a CLI-created path record, explicitly
configure its authoritative checkout, staging root and sandbox name.
Do not run project init against an existing staging clone or VM; use
project sync and config review. See [migration reference](docs/reference.md#migration).

## Scope and limitations

This is an **unpublished first Python scaffold**, not a production-tested
security product. Validate the actual Docker runtime, network policy,
filesystem exposure and credential scopes. T3 is an upstream dependency;
the installer is not cryptographically pinned. Interrupted installation
may leave temporary network allowances; inspect them manually.

No provider-specific API/PR integration, automatic restore or pruning, or
billing enforcement is implemented. The automated Linux checks use synthetic
data and simulated sandbox commands. Live macOS VM behaviour requires
separate verification on Apple Silicon. Use provider-side spending
controls separately. See [security](docs/security.md) for the trust model.

## Development

```bash
uv sync --locked
uv run poe test       # Non-live tests
uv run poe coverage   # Tests with terminal and JSON coverage reports
uv run poe check      # Lint, format check, coverage and package build
```

GitHub Actions runs the non-live suite on Linux with Python 3.11 and 3.12
for pull requests and pushes to `main`. See the
[development commands](docs/conventions/development.md)
and [testing conventions](docs/conventions/testing.md) for focused checks.

The [T3 worktree smoke-test runbook](docs/runbooks/t3-worktrees-smoke-test.md)
also describes the opt-in pytest workflow for a dedicated Apple Silicon Mac.

Poe, pytest, pytest-cov and Ruff are development-only tools. Ruff uses
standard defaults. Write descriptive function docstrings that cover
purpose, inputs, outputs and side effects where relevant. Add comments
explaining non-obvious decisions.
Keep control-flow blocks multiline and add whitespace after logical blocks.
Use the standard logging module for diagnostics (stderr); keep machine-readable
data on stdout. Never log credentials, pairing tokens, raw guest configuration
or sensitive command arguments.

Read the [ADRs](docs/decisions/) before changing architectural decisions.

## License

Apache-2.0 — see [LICENSE](LICENSE). External software retains its own
license and terms. This is an independent project, not an official
Docker/OpenAI/Anthropic/T3 product.
