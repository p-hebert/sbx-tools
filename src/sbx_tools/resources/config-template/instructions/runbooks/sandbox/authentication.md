# Provider authentication and credential boundaries

The Docker kit may mediate provider authentication through a host proxy, or
the user may separately authenticate Codex inside the VM. Inspect only
non-secret status, e.g. codex login status. A proxy sentinel or unauthenticated
gh status is not proof that no host credential exists. Do not dump auth files,
environment secrets, bearer tokens, pairing URLs or keychain contents.

Report provider authentication failures to the user. Keep OpenAI/Anthropic
provider credentials distinct from unrelated services. Do not ask for GitHub
tokens, host SSH-agent forwarding, GitHub MCP, or host secret registration.
All GitHub pushes and PRs are done by the user on the Mac.

Use only explicitly configured, guest-native MCP servers; do not discover or
attach host-executed gateway servers. Do not change authentication settings or
provider billing configuration without user direction.
