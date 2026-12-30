# Testing conventions

Read before writing/reviewing tests. [Verification](verification.md) governs TDD and completion; [ADR-010](../decisions/ADR-010-test-strategy.md) governs environments.

## Toolset

Install the locked development environment with `uv sync --locked`. Run `uv run poe test` for the non-live suite or pass paths and selectors directly to pytest, for example `uv run pytest tests/unit -k confirmation`.

- `pytest`: plain assertions, `pytest.raises(..., match=...)`, `@pytest.fixture`, `@pytest.mark.parametrize(..., ids=...)`, `tmp_path`, `monkeypatch`, `capsys`, `caplog`.
- `unittest.mock`: `patch`, `Mock`/`MagicMock`, `side_effect`; use `autospec`/`spec_set` where applicable. Patch at the lookup site.
- `pytest-cov` (coverage.py) measures statements and branches. Poe runs the shared local and CI tasks. Additional dependencies require approval.

## Test layout and isolation

- `tests/unit/` tests individual interfaces in isolation.
- `tests/integrations/` exercises components together, such as snapshot publication with real temporary files and a simulated sbx CLI.
- `tests/e2e/` runs complete local workflows through the installed CLI with disposable state.

Keep the default suite independent of real credentials, user resources, network access and live sandboxes. Mark tests that require live services with `@pytest.mark.live`. Default pytest runs deselect them. Run the [T3 worktree live tests](../runbooks/t3-worktrees-smoke-test.md#pytest-workflow) only on a dedicated Apple Silicon host with explicit authorization.

## Design and assertions

- Derive cases from contracts, acceptance criteria and failure modes. Name `test_<behaviour>_when_<condition>`; setup must establish the condition, assertions prove the outcome; never imply broader guarantees. One coherent behaviour; arrange–act–assert; descriptive fixtures and distinct parameter IDs.
- Use the narrowest stable interface. Mock external boundaries, never tested logic/results. Use real temporary files/Git repositories when semantics matter. Isolate unit/service tests from live sandboxes, credentials and network. Control time, randomness, environment; avoid arbitrary sleeps and order dependence.
- Assert independent, exact values, states, exception types/reasons (unrelated errors must fail), exit codes, outputs and side effects as applicable. Check prohibited writes, subprocesses, allowances, publication or shutdown and unchanged resources after denial/failure/recovery. Prefer observable state to mock-only assertions.
- Reject tautologies, loose truthiness, broad exceptions, fixture-only or assertion-free execution. Ask which faulty implementation could pass; strengthen tests. Example: cancellation alone cannot prove invalid-input reprompting; assert both input attempts and subsequent cancellation.
- For plausible false positives, consider targeted negative controls: substitute faulty behaviour in isolation, observe failure, restore, rerun. Prioritize security/regressions; never alter user changes/live resources.

## Cases and coverage

Cover relevant successes, alternatives, boundaries, malformed/empty input, invalid configuration, dependency failures/nonzero exits, cancellation, interruption, recovery, repetitions and regressions. Assert every affected security-critical allow/deny and consequential failure/recovery path, including prohibited side effects.

Run `uv run poe coverage` to measure the host `sbx_tools` package, including unimported modules and Python subprocesses. The packaged Linux helpers run separately in a guest and require their own verification. Use `uv run coverage html` after measurement for a local report in `htmlcov/`.

Review missing lines and branches in the terminal. The displayed percentage combines statements and branches. For separate rates, use `covered_lines / num_statements` and `covered_branches / num_branches` in the totals and per-file summaries in `coverage.json`. Report a zero denominator as inapplicable.

Coverage is informational until thresholds are ratified after baselining. Proposed affected-module targets are ≥90% statement and ≥85% branch coverage. Report aggregate and module coverage and uncovered changed branches. Explain material gaps and report diff coverage separately if supported. Test every relevant changed branch even if the targets pass. Percentages cannot replace meaningful assertions.

Never satisfy TDD with import-only/unchecked tests or game coverage through weakened/duplicate assertions, skipped cases, denominator changes, exclusions or lowered gates. Legitimate exclusions/threshold changes require approval.

## Review

Check name, setup, exercised code and independent assertions against intended behaviour. Red must expose the expected defect, not syntax, fixture or dependency failures. Report skipped tests, coverage gaps and unverified live behaviour per [verification](verification.md).
