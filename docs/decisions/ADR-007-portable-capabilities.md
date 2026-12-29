# ADR-007: Provider-independent skills and MCP

Status: Accepted for initial scaffold

## Context

Codex and Claude support common skill conventions but differing MCP registrations.

## Decision

Use shared skill folders, provider-specific instructions and a JSON MCP registry; deploy native guest config. Keep AGENTS.override.md and original Docker instructions.

## Consequences

Claude must be installed separately, no automatic provider authentication.
