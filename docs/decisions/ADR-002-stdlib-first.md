# ADR-002: Standard-library-first runtime

Status: Accepted for initial scaffold

## Context

A small standalone host tool should minimize dependencies and supply-chain surface.

## Decision

Use argparse, dataclasses, pathlib, subprocess, JSON, tomllib and tarfile. uv_build is a packaging dependency only. Ruff is a development-only dependency; pytest remains a
future development-only dependency. No application runtime dependencies are
introduced.

## Consequences

Some additional CLI ergonomics require more work; dependencies need a specific ADR.
