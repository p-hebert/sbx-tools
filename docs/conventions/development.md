# Development conventions

Read before implementation. Follow the root AGENTS.md safety, authority and approval rules.

## Commands

```bash
uv sync --locked                # Install the development environment
uv run sbx-tools --help         # CLI help
uv run poe test                 # Non-live suite
uv run pytest tests/unit -q     # Focused pytest run
uv run poe coverage             # Non-live suite with terminal and JSON coverage
uv run poe check                # Lint, format check, coverage and build
uv run ruff check .             # Lint
uv run ruff check --fix .       # Apply safe lint fixes
uv run ruff format .            # Format Python code
uv run ruff format --check .    # Verify formatting
uv build                        # Verify packaging
git diff --check                # Check whitespace errors
```

Poe tasks live in [pyproject.toml](../../pyproject.toml). The [CI workflow](../../.github/workflows/ci.yml) uses the same tasks with locked dependencies on Linux. Python 3.11 runs `test` and Python 3.12 runs `check`. Type checking is not configured. Keep this command list aligned with configured tooling.

## Implementation

- Descriptive names, blank lines between logical blocks, one idea per line, multiline control flow and early returns. Match surrounding density.
- Separate CLI registration, command dispatch and service orchestration. Match explicit action dispatch.
- Document service and command functions: purpose, inputs, outputs, side effects and failure conditions where relevant. Comments explain why, not what.
- For expected application failures, use `ToolError` or subclasses in `src/sbx_tools/core/validation.py`. Preserve argparse argument-error conventions; handle expected external failures at the CLI boundary.
- Diagnostics use standard logging on stderr; stdout carries command data, including raw review diffs.
- Reuse existing persistence mechanisms; use private permissions and atomic publication where applicable.
- Keep runtime and development dependencies separate. Invoke external commands via the shared subprocess abstraction, without interpolated host-shell commands.
- Use Ruff with repository defaults; preserve LF.
- Keep changes focused; avoid speculative abstractions. Report unrelated defects separately unless they block the requested work.

## Compatibility

Public contracts include documented CLI flags, exit codes, output formats, TOML keys and precedence, project records, review metadata, snapshot formats and ai-config layout.

Preserve existing behaviour and v3 configuration/backup compatibility. Obtain approval for breaking changes; document migration paths and add tests for existing data when changing persistent formats.

Reviews persist patches and metadata; never persist a full review worktree as the review artifact. Replay in disposable shallow checkouts.

## Git

- Inspect the working tree before editing. Do not overwrite, revert or stage existing user changes without permission.
- Keep commits focused. Use `type(scope): Capitalised summary` (scope optional), e.g. `fix(lifecycle): Preserve snapshots on shutdown failure`. Explain what changed and why in the body when useful.
- Commit, push, publish releases or open PRs only on explicit request; never rewrite history or force-push without authorization.
