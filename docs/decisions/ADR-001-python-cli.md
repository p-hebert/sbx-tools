# ADR-001: Python and uv for the host CLI

Status: Accepted for initial scaffold

## Context

The Bash prototype grew across configuration, lifecycle and review workflows.

## Decision

Use an installable Python 3.11+ package and one argparse entry point. Keep the working guest helpers as packaged resources.

## Consequences

Host orchestration is reusable and testable; guest shell remains where Linux-specific locking is used.
