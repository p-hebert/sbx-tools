# ADR-011: Generic Git core and provider metadata

Status: Accepted for initial scaffold

## Context

Repositories may live on any Git host or be local-only.

## Decision

Use native Git for clone, fetch, refs and diff. Detect GitHub/GitLab/Bitbucket host or accept override; record provider metadata. Future API adapters remain isolated on host.

## Consequences

No provider-specific authenticated APIs in v0.1.0; generic is valid.
