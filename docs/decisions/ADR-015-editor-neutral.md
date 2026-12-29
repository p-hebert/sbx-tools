# ADR-015: Editor-neutral review launch

Status: Accepted for initial scaffold

## Context

GitLens-specific APIs are unnecessary for code review.

## Decision

Launch an executable/argument array from CLI/settings/EDITOR with disposable checkout path. Staged mode works in native SCM panel. Explicit cleanup only for an editor that waits.

## Consequences

No automatic extension activation or GitLens dependency; restricted editor mode recommended; retained temp checkout requires cleanup.
