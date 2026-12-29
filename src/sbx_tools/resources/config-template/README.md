# ai-config

Host-owned configuration for Codex and Claude in Docker Sandboxes.
Only commit reviewed, non-secret instructions, skills and MCP definitions.
The deployment tool reads committed HEAD and never mounts this repo in a VM.

- skills/common: portable SKILL.md folders
- skills/codex and skills/claude: provider-specific folders
- instructions: common and provider-specific .md files
- mcp/registry.json: shared server definitions; no secrets
- mcp/servers: reviewed source of optional guest-local stdio servers
- profiles: named JSON allowlists of skills, instructions and MCP servers

Default enables a sample ADR skill and no MCP servers. The demo-app profile
is an example, not an assumption about your actual repository. Remote docs MCP
is declared but disabled unless a profile explicitly lists it.

Do not put tokens, real private keys, OAuth state or local machine config in Git.
A private GitHub repository is not a secret vault. Review git diff --cached.

## Sandbox operating guidance

This layout originated in revision three of the shell-script configuration
prototype; it is independent of the sbx-tools CLI version.

instructions/sandbox.md is loaded for every profile. instructions/runbooks/
contains topic-specific documentation deployed alongside the skills; agents
read only relevant runbooks. Codex uses the global AGENTS.override.md without
deleting Docker's original instructions. Claude uses its managed instruction
block. Existing repositories can run sbx-config-upgrade to add these templates
without altering profiles or existing files.
