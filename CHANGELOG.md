# Changelog

## Unreleased

- Fix `review remove` reporting an invalid action after successfully deleting a saved review.
- Default new T3 conversations in freshly provisioned sandboxes to independent
  worktrees based on the selected local branch. Preserve explicit T3 settings
  on repeat provisioning.

## 0.1.0 — Python scaffold

- Single uv-managed CLI, stdlib-only runtime, packaged guest helpers.
- Generic local Git workflow and optional hosting metadata.
- TOML settings, starter pack overrides, v3 compatible config deployment.
- Persistent patch/JSON reviews and temporary shallow staged or target checkouts.
- Explicit sbx bootstrap/configuration, diagnostics and lifecycle commands.
- ADRs, documentation, Apache-2.0 license. Pytest and CI deferred.
- Readability refactor and Ruff development tooling; no intentional CLI or
  configuration format changes.

- Address initial code review: explicit source checkout location, standard
  logging, documented service functions, separate settings/T3/validation
  modules, provider detection in Git service, expanded README and ADR.
- Stream configuration archives and check payload budgets before transfer.
  Human-facing diagnostics move to stderr; diff mode preserves raw stdout.

- Retry invalid confirmation input; allow project initialization to resume
  from durable checkpoints while verifying VM identity and mount boundaries.
- Expose the guest T3 stop helper as `t3 stop`, independent of VM shutdown
  and conversation snapshots; include the recovery command in install errors.
