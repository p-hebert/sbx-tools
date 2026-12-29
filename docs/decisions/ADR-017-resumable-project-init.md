# ADR-017: Resumable project initialization

Status: Accepted for initial scaffold live acceptance revision

## Context

Live usage showed that a mistyped confirmation cancelled a multi-step
initialization, and retrying encountered already-created resources.

## Decision

Reprompt on unrecognized input. Explicit refusal, empty input and EOF cancel;
never infer approval. Track project initialization checkpoints in the private
host record, with atomic replacement and a per-project advisory lock. Clone
into a temporary sibling and publish only a successful clone. Validate local
remotes and inspect the sandbox ID, agent, source and read-only host mounts
before any reuse. Existing records without an ID require explicit confirmation.
Skip completed steps; never recreate a previously recorded missing sandbox.
Explicit cancellation is reported as a normal nonzero exit, not a traceback.

## Consequences

A completed initialization is a verified no-op. Failed setup can recover
without VM deletion, but conflicting or missing recorded resources require
manual repair. Crash windows between an external action and its durable
checkpoint can repeat verification or safe provisioning. No claim of
cross-process/VM transactional atomicity; simultaneous manual Docker/Git
changes are unsupported. The inspector fails closed for unrecognized schema.
A hard crash can leave temporary network rules or a temporary clone directory;
review and clean those manually.
