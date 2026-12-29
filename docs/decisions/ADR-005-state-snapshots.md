# ADR-005: Host-initiated conversation snapshots

Status: Accepted for initial scaffold

## Context

Conversation history must outlive VM loss without shared writable mounts.

## Decision

Stop managed server, lock guest, stream selected files, validate archive readability, then stop VM. Keep original v3 archive paths.

## Consequences

Backups may contain secrets, are not encrypted or guaranteed complete; recovery/pruning not automatic.
