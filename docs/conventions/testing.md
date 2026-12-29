# Testing conventions

Read before writing/reviewing tests. [Verification](verification.md) governs TDD and completion; [ADR-010](../decisions/ADR-010-test-strategy.md) governs environments.

## Toolset

Planned development tooling (not installed yet):

- `pytest`: plain assertions, `pytest.raises(..., match=...)`, `@pytest.fixture`, `@pytest.mark.parametrize(..., ids=...)`, `tmp_path`, `monkeypatch`, `capsys`, `caplog`.
- `unittest.mock`: `patch`, `Mock`/`MagicMock`, `side_effect`; use `autospec`/`spec_set` where applicable. Patch at the lookup site.
- `pytest-cov` (coverage.py): statement/branch reports. Once configured: `uv run pytest --cov=sbx_tools --cov-branch --cov-report=term-missing`. No additional dependencies without approval.

## Design and assertions

- Derive cases from contracts, acceptance criteria and failure modes. Name `test_<behaviour>_when_<condition>`; setup must establish the condition, assertions prove the outcome; never imply broader guarantees. One coherent behaviour; arrange–act–assert; descriptive fixtures and distinct parameter IDs.
- Use the narrowest stable interface. Mock external boundaries, never tested logic/results. Use real temporary files/Git repositories when semantics matter. Isolate unit/service tests from live sandboxes, credentials and network. Control time, randomness, environment; avoid arbitrary sleeps and order dependence.
- Assert independent, exact values, states, exception types/reasons (unrelated errors must fail), exit codes, outputs and side effects as applicable. Check prohibited writes, subprocesses, allowances, publication or shutdown and unchanged resources after denial/failure/recovery. Prefer observable state to mock-only assertions.
- Reject tautologies, loose truthiness, broad exceptions, fixture-only or assertion-free execution. Ask which faulty implementation could pass; strengthen tests. Example: cancellation alone cannot prove invalid-input reprompting; assert both input attempts and subsequent cancellation.
- For plausible false positives, consider targeted negative controls: substitute faulty behaviour in isolation, observe failure, restore, rerun. Prioritize security/regressions; never alter user changes/live resources.

## Cases and coverage

Cover relevant successes, alternatives, boundaries, malformed/empty input, invalid configuration, dependency failures/nonzero exits, cancellation, interruption, recovery, repetitions and regressions. Assert every affected security-critical allow/deny and consequential failure/recovery path, including prohibited side effects.

Measure statement and branch coverage once configured. Proposed affected-module targets: ≥90% statement, ≥85% branch; ratify thresholds after baselining, then enforce through runner/CI. Report aggregate/module coverage and uncovered changed branches; explain material gaps; report diff coverage separately if supported. Test every relevant changed branch even if the targets pass; percentages cannot replace meaningful assertions.

Never satisfy TDD with import-only/unchecked tests or game coverage through weakened/duplicate assertions, skipped cases, denominator changes, exclusions or lowered gates. Legitimate exclusions/threshold changes require approval.

## Review

Check name, setup, exercised code and independent assertions against intended behaviour. Red must expose the expected defect, not syntax, fixture or dependency failures. Report skipped tests, coverage gaps and unverified live behaviour per [verification](verification.md).
