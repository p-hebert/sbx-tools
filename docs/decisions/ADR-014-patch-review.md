# ADR-014: Patch and metadata reviews with shallow temporary checkout

Status: Accepted for initial scaffold

## Context

Persisting a full review worktree is expensive and risks changing trusted Git state.

## Decision

Save binary-capable full-index diff based on unique merge base and JSON with exact base/target/tree/hash. Replay in independent temp Git repo fetching depth 1 from local source, apply to index, verify resulting tree. Branch mode exact target shallow only; diff mode text.

## Consequences

Base object must remain available, patches are not complete trees or signed. No host staging, branch modification or publishing.
