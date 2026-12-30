# Architecture

## Module boundaries

| Module | Responsibility |
|---|---|
| `cli.py` | argparse, command dispatch, logging setup, process-level private creation mask and error-to-exit-code conversion. |
| `commands/` | Route CLI arguments to host operations; setup and settings commands are explicit host-side actions. |
| `core/process.py` | Checked argument-vector subprocess calls, streamed stdout, routine approval and private directory creation. |
| `core/validation.py` | Identifier, path and application precondition checks. |
| `core/settings.py` | TOML parsing, precedence and host paths. |
| `core/logging_config.py` | Human-facing diagnostics on stderr. |
| `services/git.py` | Explicit local project path resolution, staging, Git refs and provider metadata. |
| `services/configuration.py` | Compile selected config from committed HEAD; send data and standalone helper to guest; initialize/upgrade starter packs. |
| `services/sbx.py` | Host sbx command wrapper and start/inspect operations. |
| `services/t3.py` | Guest T3 installation, workspace preference seeding, helper deployment and loopback SSH tunnel. |
| `services/lifecycle.py` | Sandbox creation and stop-with-snapshot orchestration. |
| `services/review.py` | Patch/metadata persistence and isolated review replay. |
| `resources/guest/` | Linux-only helpers; Python deployment helper is transmitted as standalone source and configures its own logging. |
| `resources/config-template/` | Bundled credential-free ai-config starter. |

## Service flows

### Configuration sync

1. Resolve the config repository and profile from CLI/settings.
2. `configuration.committed()` streams Git archive at the exact HEAD revision;
   it reads safe regular entries only and enforces the input byte budget.
3. `configuration.build()` selects profile, collects shared runbooks, provider
   instruction fragments and skills, validates selected MCP specs, and builds
   the file mapping plus SHA-256 manifest. Enforce compiled byte budget.
4. `configuration.sync()` reports the selected revision/resources, confirms
   apply and sends archive bytes to the packaged guest helper through sbx exec.
5. Guest helper verifies manifest hashes, detects unmanaged collisions/drift,
   takes the lifecycle lock for apply and publishes a versioned release.
   Codex override and Claude managed block, native skills and MCP entries are
   updated. Previous config is retained for best-effort rollback.

Review runs the comparison portion without applying native config changes.
Hashing catches ordinary inconsistencies; it cannot attest a malicious guest.

### Project sync and review

Project init records explicit source/stage/VM paths; Git transfer never requires
a hosting API. Project sync fast-forwards the clean staging base. The guest
fetches its local origin. Review fetches the committed guest task through staging
into remote-tracking refs on the host, calculates the unique merge base and
saves a full-index binary patch with base and target IDs. Replay uses a separate
depth-one checkout of the exact recorded revision, checks the applied index
tree, then opens the configured editor if requested. Authoritative index and
branch are untouched. Raw diff mode is stdout data, not a diagnostic log.

### Lifecycle

Creation delegates sbx VM start and then calls the T3 service and config
compiler. T3 install explicitly confirms temporary egress and upstream
installer execution in the guest. After checking the installed release
and its workspace settings, it sends the preference seeder to the guest.
The seeder shares the lifecycle lock with T3 startup and atomically updates
T3's native settings after validating an existing settings file with T3's
doctor command in a temporary data directory. The project journal advances
to `t3_ready` after the preference and lifecycle helpers are ready.
Stop confirms quiescence, streams an archive into a partial directory,
checks gzip and tar readability and renames it before stopping the VM.
No guest process receives a writable mount of the host archive directory.

## Trust and resource limits

Host files and guest-sourced artifacts are not the same trust domain.
Python logging avoids raw command arguments and emits diagnostics separately
from review data. The CLI's temporary `umask(0o077)` masks group/other
permissions on newly created files and directories, including subprocess
creations, and restores the calling process's previous mask. It does not
retroactively change existing files or encrypt anything.

The host config reader caps retained ordinary input file bytes at 32 MiB;
the compiled file payload and guest reader use a 40 MiB cap including the
manifest. The additional budget accounts for provider duplication and
metadata, but is not guaranteed to fit every profile. These are deliberately
conservative operational budgets, not memory quotas, context limits or an
isolation guarantee. To change them, update the host and guest limits together.
The tar formats and marker `override-v3` stay compatible with the earlier
shell-script configuration convention.

See [security](security.md), [CLI reference](reference.md) and the accepted
[decisions](decisions/).
