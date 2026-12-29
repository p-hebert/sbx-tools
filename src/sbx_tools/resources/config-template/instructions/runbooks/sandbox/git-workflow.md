# Git workflow: private sandbox clone

The intended layout is a read-only staging repository on the Mac and a
private clone in the VM. Inspect git remote -v, git status and the presence
of /run/sandbox/source. Do not assume origin is GitHub. The host configuration
should make the read-only source origin; verify before fetching.

Use git fetch origin and branch from the intended committed base, e.g.
git switch -c feat/my-task origin/main. If origin is not the local source,
report it; the VM may have a read-only /run/sandbox/source. Do not change
remotes to a public Git service without user instruction.

Review changes, tests and status; make local commits when asked. No git push,
gh auth login or gh pr create inside the VM. The user retrieves committed
branches on the Mac via ai-project-review, reviews them and publishes manually.
A conversation backup does not include uncommitted code. Git history and
ignored files may contain secrets: do not extract or transmit them.

Do not use force resets, destructive cleanup or alter unrelated branches.
If not in clone mode, tell the user instead of assuming isolated writes.
