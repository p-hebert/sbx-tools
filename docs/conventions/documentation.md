# Documentation conventions

## Keep docs in sync

Update relevant documents in the same change:

| Document | Update when |
| --- | --- |
| [CLI reference](../reference.md) | Commands, flags, public behaviour or configuration change |
| [README](../../README.md) | User-facing workflows, installation or limitations change |
| [Architecture](../architecture.md) | Module boundaries or data flows change |
| [Security](../security.md) | Trust boundaries, security assumptions or operational risks change |
| [ADRs](../decisions/) | Architectural decisions change |
| [Changelog](../../CHANGELOG.md) | Notable user-facing changes (under Unreleased) |

Document current public behaviour without silently promoting implementation defects into contracts or changing accepted decisions.

## Document structure

Use plain Markdown, relative links and reproducible commands. State preconditions; avoid duplicating rules.

| Document | Required structure |
| --- | --- |
| ADR (`docs/decisions/`) | Title and status, context, decision, alternatives considered, consequences. Mark new decisions proposed until approved; supersede rather than silently rewrite accepted decisions. |
| Convention (`docs/conventions/`) | Purpose and scope, rules, examples, rationale and exceptions. |
| Runbook (planned `docs/runbooks/`) | Purpose, prerequisites, safety constraints, numbered steps, expected outcomes, verification and recovery. |
| Reference | Current public behaviour, inputs, outputs, defaults, errors and examples where relevant. |
| Architecture | Module responsibilities, data flows, trust boundaries and relevant ADRs. |

Use dedicated templates in `docs/templates/` once introduced. Until then, follow the structures above. Do not create placeholder documentation or skills merely to satisfy a directory layout.
