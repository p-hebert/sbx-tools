# ADR-012: Hierarchical TOML configuration

Status: Accepted for initial scaffold

## Context

Host defaults alone cannot support different checkout layouts.

## Decision

Use TOML settings, project keys, environment and explicit CLI precedence; project init persists local checkout mapping. No credentials in settings.

## Consequences

Settings editing is explicit; stdlib tomllib reads only.
