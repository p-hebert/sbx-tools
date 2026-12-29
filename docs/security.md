# Security and trust model

## Intended boundaries

- The Mac and its sbx CLI/daemon are trusted by the user. This toolkit does
  not implement the isolation or audit the Docker runtime.
- Guest code, project output, and archive bytes are untrusted even after
  a successful command. Do not execute generated code directly on the host.
- Clone-mode source is read-only but visible, including history and potentially
  sensitive files. Review the contents before attachment.
- Config is copied from committed Git HEAD; it is not protected against a
  guest that rewrites its private copies or falsifies deployment status.
- Guest-native MCP processes can access what that guest can access. Host
  MCP gateway processes may run outside the microVM, so avoid registering
  host executables or broadly authorized remote connectors.
- Disable shared writable mounts, SSH-agent forwarding, and GitHub credential
  injection; approve only narrow network destinations. Host policy changes
  affect the actual boundary, while Markdown instructions are behavioral
  guidance only.
- T3 binds guest loopback and SSH forwards to Mac loopback. Pairing tokens
  are secrets; other local applications may still have access to local ports.

## Operational limitations

The T3 installer executes an upstream script inside the VM after confirmation.
A version can be selected, but the upstream bootstrap is not cryptographically
pinned by this toolkit. Review the installer, provenance and allowed domains.
An interrupted bootstrap can leave temporary network rules. Audit them.

The stop helper checks process state heuristically and validates archive
readability, not completeness, authenticity or absence of secrets. Archives
may contain sensitive content. They use private filesystem modes, not
encryption; keep them out of Git, sync services and public bug reports. Back
up code separately and test recovery before removal.

No tool here enforces hard API spending caps. Provider authorization, usage
limits, provider terms and billing must be configured independently.

## Reporting problems

Report security-sensitive bugs privately to the repository maintainer, using
GitHub private vulnerability reporting if enabled. Do not attach real
credentials, private conversation history, pairing tokens or unredacted
host paths to public issues.
