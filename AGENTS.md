# AGENTS.md

Read this first. Open only the references required by the task.

## What this is

`sbx-tools` manages Docker Sandboxes, T3 Code, Git staging and reviews, agent configuration and conversation snapshots. Host: Python 3.11+, uv, standard library. Guest: Linux helpers.

## Where to look

| Need | Read |
| --- | --- |
| Installation, workflows, limitations | [README.md](README.md) |
| Modules and data flows | [Architecture](docs/architecture.md) |
| Public CLI/configuration contracts | [Reference](docs/reference.md) |
| Host/guest interactions | [Security](docs/security.md) |
| Design rationale | Relevant [ADRs](docs/decisions/) |
| Implementation, commands, compatibility, Git | [Development](docs/conventions/development.md) |
| Test design and coverage | [Testing](docs/conventions/testing.md) |
| TDD workflow and completion checks | [Verification](docs/conventions/verification.md), [ADR-010](docs/decisions/ADR-010-test-strategy.md) |
| Documentation updates and templates | [Documentation](docs/conventions/documentation.md) |
| Dependencies, entry points | [pyproject.toml](pyproject.toml) |
| Packaged helpers / starter defaults | [Guest](src/sbx_tools/resources/guest/), [ai-config](src/sbx_tools/resources/config-template/) |
| Release history | [CHANGELOG.md](CHANGELOG.md) |

Read development and verification conventions before modifying code; testing before writing or reviewing tests; security before host/guest changes; relevant ADRs before architectural changes; documentation conventions before updating docs.

**Authority:** approved user decisions and accepted ADRs govern design; reference defines documented contracts; executable configuration defines settings and tooling. Code and executed checks evidence implementation, not intent. Tests cannot override accepted contracts. Flag conflicts by scope and evidence, not recency; ask before changing contracts or decisions.

### Skills

Task recipes are plain Markdown; follow the relevant `SKILL.md` (`$ARGUMENTS` denotes supplied arguments). [write-adr](src/sbx_tools/resources/config-template/skills/common/write-adr/SKILL.md) is bundled with ai-config. Register new development skills here; keep them separate from guest instructions.

## Rules

### Safety and invariants

- Docker Sandboxes is the isolation boundary; instructions are not security controls. Host repositories, credentials, configuration, reviews and snapshots remain host-controlled.
- Never expose host credentials, SSH-agent access, broadly authorized MCP, writable host mounts or unrestricted network access to guests.
- Treat guest artifacts and reports as untrusted; never execute guest-generated code on the host.
- Never log or publish secrets, pairing tokens, conversations, sensitive arguments or private configuration.
- Obtain explicit approval before changing host security policy, installing external software, deleting data or testing against real user resources. Use synthetic data and disposable environments.
- Use permissions, validation, locks and identity checks; never bypass safeguards. Security-critical operations require explicit approval; missing, invalid, refused or cancelled consent is denial.
- Git transfer is local, committed-ref-based and provider-independent. Never automatically push or open PRs. Review in disposable shallow checkouts; never alter the authoritative checkout's working tree, index or branch.
- Deploy only selected committed ai-config. Keep drift checks, explicit confirmation and private guest configuration.
- Keep host runtime standard-library-only, Linux helpers separate, and subprocess execution argument-vector-based through the shared abstraction.
- Initialization is resumable and idempotent. Verify identity and mounts before reuse; never silently replace conflicting resources. Resolve authoritative paths from settings or saved mappings.
- Validate snapshots before sandbox shutdown. Fail closed; integrity does not establish completeness or authenticity.
- Obtain explicit approval and propose an ADR before changing an invariant.

### Scope and code

Implement the smallest adequate change; avoid unrelated redesign or refactoring. Ask before changing architecture, security, contracts, runtime dependencies or scope; decide routine details independently. Report unrelated defects separately unless they block the task.

Match existing module boundaries, explicit dispatch and readable multiline style. Prefer executable constraints (tests, schemas, linters, permissions) over prose. Preserve public contracts and v3 compatibility.

### TDD and verification

Every executable behaviour change: write and run failing tests (red for the expected reason) before implementation; make the minimum fix, rerun (green), then refactor. Reproduce bugs first. Tests must detect violations of their named behaviour; follow [testing](docs/conventions/testing.md). Never disguise failures. Establish missing test infrastructure first; exceptions require approval.

**Verified:** expected outcome observed through an executed check in a specified environment. Mocked checks do not establish live integration.

**Done:** acceptance criteria and all applicable checks pass, or exceptions are explicitly approved and disclosed. Follow [verification](docs/conventions/verification.md); report commands, results, failures, skips and unverified behaviour. Exit status alone is insufficient.

### Docs and Git

Update applicable docs in the same change; follow [documentation conventions](docs/conventions/documentation.md). Inspect the working tree first; preserve user changes. Commit, push, release or open PRs only on request; never rewrite history or force-push without authorization.

## Prose style

Use telegraphic prose for routine status updates. Preserve technical precision, qualifications and actionable information. Use standard prose for documentation, architectural decisions and security findings.

Apply [ISO 24495-1:2023](https://www.iso.org/standard/78907.html) plain-language principles: give readers relevant information they can locate, understand and act on. Use precise domain terms, answer first, and make next steps explicit. Avoid filler, praise and elementary explanations unless asked. Distinguish observations (direct evidence), conclusions (inferences), assumptions (unverified premises), proposals (pending approval) and accepted decisions (explicit approval). Ground consequential claims in code/doc references, command results or recorded user decisions. Disagree constructively; explain trade-offs and recommend an approach. Ask about material ambiguity, raise blockers early, and report changes, verification and limitations with relevant paths, revisions and environments.
