# Verification conventions

Read before modifying code. See the root AGENTS.md definitions of verified and done, and [ADR-010](../decisions/ADR-010-test-strategy.md).

## Test-driven development

Read [testing conventions](testing.md) before writing or reviewing tests. For every executable behaviour change:

1. Write tests for the intended behaviour; run them and observe failure for the expected reason. For bug fixes, reproduce the defect.
2. Implement the minimum change only after red.
3. Rerun tests; refactor while preserving green.
4. Run the applicable completion checks below.

Test observable contracts, error paths and recovery, not incidental implementation details. Never weaken assertions, skip failures or change expectations to disguise a defect.

Pure refactors require passing existing or characterization tests before and after. Documentation-only changes require applicable checks, not artificial failing tests. Establish missing test infrastructure first; obtain an explicit exception if test-first development is impractical.

Isolate the default suite from live sandboxes, credentials and network access. Use temporary Git repositories and mock external-command boundaries where appropriate. Live tests are opt-in.

## Completion checks

Run `uv sync --locked` and `uv run --locked poe check` to reproduce the Python 3.12 CI checks. The coverage task runs the full non-live suite. CI also runs `uv run --locked poe test` with Python 3.11. Check whitespace with `git diff --check`.

- Red and green evidence for behaviour changes.
- Full configured non-live test suite, coverage review against [testing conventions](testing.md), lint, format and configured type checks.
- End-to-end checks for affected user-facing flows where the environment is available and authorized.
- Successful build for packaging or packaged-resource changes.
- Applicable documentation updates.

Verify the actual outcome, not just an exit status. Distinguish mocked checks, local tests and live macOS/Docker Sandbox integration. Report commands and outcomes, including failures, skips and environment limitations. Identify unverified behaviour. Never claim done when a required check failed or was skipped without explicit approval.
