# ADR-010: Separate mocked and live tests

Status: Accepted for initial scaffold

## Context

Virtualization is not reliably available on hosted CI.

## Decision

Future pytest unit/mocked suites on Linux and optionally Mac; live tests on a dedicated Apple Silicon host. No test suite or CI in scaffold.

## Consequences

Initial build/smoke validation does not prove runtime compatibility.
