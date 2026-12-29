# ADR-013: Packaged and overridable starter packs

Status: Accepted for initial scaffold

## Context

Separate tool distribution from user-owned config repository.

## Decision

Package a credential-free v3 starter with skills, profiles and runbooks; init/upgrade accept local starter path and destination. Existing custom config preserved.

## Consequences

Upgrade refuses differing targets; review additions and commit manually.
