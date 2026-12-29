# ADR-006: Deploy only committed config

Status: Accepted for initial scaffold

## Context

Work-in-progress and ignored host secrets must not be copied inadvertently.

## Decision

Compile selected files from Git HEAD into a hashed payload; guest applies private versioned config and reports ordinary drift.

## Consequences

Must commit before sync; no protection against forged guest state.
