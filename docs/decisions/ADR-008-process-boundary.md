# ADR-008: Separate commands from process execution

Status: Accepted for initial scaffold

## Context

Future tests need replaceable external commands.

## Decision

Use services for Git, sbx, config, lifecycle and review, and core subprocess wrapper with argument lists rather than shell interpolation.

## Consequences

Guest helper transmission still relies on documented sbx command behavior; full dependency injection and tests later.
