# ADR-016: Explicit source repositories and separate diagnostics

Status: Accepted for review revision of initial scaffold

## Context

Review feedback identified a host-specific assumed repository location,
ad hoc print calls, and an insufficiently explained config byte budget.

## Decision

Do not assume an authoritative Git root. Resolve an explicit CLI/environment/
project path, a prior project record, or an explicitly configured global root.
Retain configurable defaults for tool-owned staging, config, reviews and state.

Use standard Python logging for human diagnostics on stderr. Raw patch output
remains stdout data. Guest deployment is standalone and configures logging
locally. Do not log raw subprocess arguments or credentials.

Retain the private creation mask for host artifacts, restoring it on exit.
Stream source archives, validate the existing 32 MiB input budget and align
compiled and guest file-content caps at 40 MiB. These are operational resource
limits, fixed until a consciously documented policy change.

## Consequences

Previously implicit source paths must be configured on first use. Scripts
that parsed former status stdout must use stderr or the persisted artifact.
Patch mode is suitable for piping without status prefixes. Guest configuration
archive and review metadata schemas remain unchanged. No new runtime
dependencies or host/guest privileges are introduced.
