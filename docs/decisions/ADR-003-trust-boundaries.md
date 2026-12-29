# ADR-003: Host and guest trust boundaries

Status: Accepted for initial scaffold

## Context

Agents and project outputs are untrusted; Docker microVM is the actual boundary.

## Decision

Keep host credentials, authoritative checkouts, config and archives on host. Clone source read-only, no shared writable state, no host-executed MCP by default. Human authorizes host actions.

## Consequences

Guest copies are not tamper-proof; configuration instructions cannot enforce security.
