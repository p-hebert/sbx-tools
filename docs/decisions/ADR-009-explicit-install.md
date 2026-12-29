# ADR-009: Dependency installation is explicit

Status: Accepted for initial scaffold

## Context

Installing sbx or changing security policy affects the trusted host.

## Decision

Separate install sbx, configure sbx and doctor. Confirm changes; install official Homebrew tap on supported Mac only. T3 upstream installer displayed before guest execution.

## Consequences

Other host platforms manual; no billing or login automation.
