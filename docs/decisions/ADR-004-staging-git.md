# ADR-004: Host-controlled staged Git transfer

Status: Accepted for initial scaffold

## Context

Agents should work without remote Git credentials.

## Decision

Use local staging clones and clone-mode guests; transfer committed refs via Docker remotes and host-local Git. Never push or open PR automatically.

## Consequences

Uncommitted guest edits are not transported; fetch before deleting VM.
