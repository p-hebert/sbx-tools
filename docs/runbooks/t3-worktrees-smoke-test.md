# T3 worktree smoke test on macOS

Run these checks on an Apple Silicon Mac with Docker Sandboxes, Git, SSH, uv,
and an already configured Codex provider for disposable sandboxes. Use a host
checkout of the candidate revision. For the manual steps, use a fresh Bash
shell and keep the shell variables until cleanup.

Use only the generated sandbox names and throwaway paths below. Approve the
normal installer prompts after reviewing the script and destinations. Use
the existing Docker provider access for these synthetic prompts. Keep
pairing links, credentials, snapshots and raw T3 settings private. Do not use
`codex-sbx-tools`, personal project sandboxes or provider credentials for Git.

## Pytest workflow

From the candidate checkout, run the live tests in an interactive terminal.

```bash
uv run --locked pytest -s -m live tests/e2e/test_t3_worktrees_live.py
```

The tests use the installed candidate CLI and guest T3 CLI to cover ST-01
through ST-09. Two tests provision independent disposable sandboxes and run
small synthetic turns with Codex `gpt-6.1-terra` at low reasoning effort.
They choose free loopback ports and use separate scratch repositories, staging
checkouts, settings and snapshot directories.

The tests pass `--yes` for routine confirmations. The terminal shows the
installer's approval prompts. The full output goes to the printed private
`install.log` path. Review that file before approving execution.

The tests check conversation persistence through T3's CLI. They set the
native preference while T3 is stopped for ST-07. Use the manual steps below
to exercise the browser project chooser and settings control.

Pytest prints the sandbox name and private evidence directory for each test.
Teardown runs after success, test failure, or partial setup. It removes the
verified test sandbox, scratch repositories, snapshots, and project records.
The private evidence directory retains `evidence.jsonl` and `install.log`.
If teardown reports an identity or removal failure, use the printed
resource names to diagnose it before manual cleanup. The default test suite
deselects live tests.

## Manual setup

Set `CANDIDATE` to the reviewed checkout. Record its revision and local diff
summary so the results identify the code tested. The commands use the CLI
from that checkout, an isolated uv environment and smoke-specific paths.

```bash
CANDIDATE=/absolute/path/to/reviewed/sbx-tools
test -f "$CANDIDATE/pyproject.toml"
uname -sm
sbx --version
git --version
uv --version
git -C "$CANDIDATE" rev-parse HEAD
git -C "$CANDIDATE" status --short

umask 077
RUN=$(mktemp -d "$HOME/sbx-t3-smoke.XXXXXXXX")
RUN=$(cd "$RUN" && pwd -P)
TAG=$(basename "$RUN" | tr '[:upper:]' '[:lower:]' | tr . -)
P1="$TAG-one"
P2="$TAG-two"
VM1="codex-$P1"
VM2="codex-$P2"
BASE=release/smoke
mkdir "$RUN/staging" "$RUN/state" "$RUN/reviews"
printf '[defaults]\nbase_branch = "%s"\n' "$BASE" > "$RUN/settings.toml"
unset SBX_T3_VERSION SBX_BASE_BRANCH

candidate() {
  UV_PROJECT_ENVIRONMENT="$RUN/venv" uv run --project "$CANDIDATE" --locked \
    sbx-tools --settings-file "$RUN/settings.toml" --config-root "$RUN/empty-ai-config" \
    --workspace-root "$RUN/staging" --state-root "$RUN/state" --reviews-root "$RUN/reviews" "$@"
}

print_tunnel_command() {
  printf 'umask 077\nRUN=%q\nCANDIDATE=%q\n' "$RUN" "$CANDIDATE"
  declare -f candidate
  printf 'candidate t3 start %q --port %q\n' "$1" "$2"
}

make_repo() {
  git init --template= -b "$BASE" "$1" &&
    printf 'original\n' > "$1/shared.txt" &&
    git -C "$1" add shared.txt &&
    git -C "$1" -c user.name='Smoke Test' -c user.email=smoke@example.invalid \
      -c commit.gpgSign=false commit -m 'Initial smoke base'
}

read -r PORT1 PORT2 < <(python3 - <<'PY'
import socket
with socket.socket() as a, socket.socket() as b:
    for sock in (a, b):
        sock.bind(("127.0.0.1", 0))
    print(a.getsockname()[1], b.getsockname()[1])
PY
)

printf 'Root=%s\nVMs=%s,%s\nPorts=%s,%s\n' "$RUN" "$VM1" "$VM2" "$PORT1" "$PORT2"
sbx ls -q
```

Confirm both names are absent from `sbx ls -q`. The host ports are probed
before use. If another process takes one, choose another free port. Use a
fresh browser profile or private window for these loopback origins.

```bash
guest_git() {
  local vm=$1 checkout=$2
  shift 2
  sbx exec --no-progress "$vm" git -C "$checkout" "$@"
}

prefs() {
  sbx exec --no-progress "$1" python3 -c '
import json
from pathlib import Path
path = Path.home() / ".t3/userdata/settings.json"
settings = json.loads(path.read_text())
print(json.dumps({k: settings[k] for k in (
    "defaultThreadEnvMode", "newWorktreesStartFromOrigin"
)}))
'
}

primary_at() {
  local vm=$1 checkout=$2 revision=$3
  test "$(guest_git "$vm" "$checkout" branch --show-current)" = "$BASE" &&
    test "$(guest_git "$vm" "$checkout" rev-parse HEAD)" = "$revision" &&
    test -z "$(guest_git "$vm" "$checkout" status --porcelain)" &&
    guest_git "$vm" "$checkout" diff --cached --quiet &&
    test "$(guest_git "$vm" "$checkout" show HEAD:shared.txt)" = original
}
```

## ST-01 · Fresh provisioning

```bash
SRC="$RUN/source-one"
make_repo "$SRC"
ORIGINAL=$(git -C "$SRC" rev-parse HEAD)
candidate project init "$P1" --repo "$SRC" --provider generic
sbx exec --no-progress "$VM1" /home/agent/.local/bin/t3 --version
prefs "$VM1"
PRIMARY=$(sbx exec --no-progress "$VM1" git rev-parse --show-toplevel)
printf 'Primary=%s\nInitial HEAD=%s\n' "$PRIMARY" "$ORIGINAL"
guest_git "$VM1" "$PRIMARY" remote get-url origin
guest_git "$VM1" "$PRIMARY" worktree list --porcelain
test ! -e "$SRC/t3.json"
sbx exec --no-progress "$VM1" test ! -e "$PRIMARY/t3.json"
primary_at "$VM1" "$PRIMARY" "$ORIGINAL"
```

Expect one worktree on `release/smoke`, a local clone-mode origin
(`/run/sandbox/source`), and `worktree` and `false` as the two preferences.
If `sbx exec` opens outside the clone, use the sandbox's private clone path
for `PRIMARY` and verify its origin and HEAD before proceeding. An empty
ai-config root is intentional. Record the T3 version and initial revision.

## ST-02 · First conversation

Run `print_tunnel_command "$VM1" "$PORT1"` in the setup shell. Paste its
output into a second Bash terminal and leave the tunnel running in the
foreground. Keep the setup shell for the checks below. Starting the tunnel
as a background job can suspend it when `sbx` reads from the terminal.

Open `http://127.0.0.1:$PORT1` and pair locally if prompted. Paste the exact
guest path printed as `PRIMARY` into T3's project folder chooser. Docker
may give the private clone the same absolute path as the staging checkout
on the Mac. The chooser uses the sandbox's filesystem. Start a fresh
conversation with the default workspace and the initial `release/smoke` base.
Leave the workspace mode at its initial selection.

Ask it to create and commit only `first.txt` with content `first`. In each
smoke prompt, instruct the agent to use its assigned directory and commit
with `git -c user.name='Smoke Test' -c user.email=smoke@example.invalid -c commit.gpgSign=false commit`.
Ask it to avoid branch switching and remote operations.

```bash
guest_git "$VM1" "$PRIMARY" worktree list --porcelain
# Paste the new worktree directory from the preceding inventory.
WT1=/absolute/guest/path/to/first-worktree
BR1=$(guest_git "$VM1" "$WT1" branch --show-current)
FIRST=$(guest_git "$VM1" "$WT1" rev-parse HEAD)
test "$WT1" != "$PRIMARY"
test -n "$BR1" && test "$BR1" != "$BASE"
test "$(guest_git "$VM1" "$WT1" rev-parse --show-toplevel)" = "$WT1"
test "$(guest_git "$VM1" "$WT1" rev-parse HEAD^)" = "$ORIGINAL"
test "$(guest_git "$VM1" "$WT1" diff --name-only HEAD^ HEAD)" = first.txt
test "$(guest_git "$VM1" "$WT1" show HEAD:first.txt)" = first
primary_at "$VM1" "$PRIMARY" "$ORIGINAL"
printf 'First thread branch=%s commit=%s\n' "$BR1" "$FIRST"
```

The committed change and parent identify where the original conversation
ran. Record the conversation title and thread URL for the restart check.

## ST-03 · Parallel conversations

Keep the first thread open. Open another fresh thread in the same project
with the default workspace and the same base. Prompt both threads while
both are open. Ask the first to replace the contents of the tracked file
`shared.txt` with `alpha` and commit. Ask the second to replace its copy
with `beta` and commit. Use the same per-commit identity as in ST-02.

```bash
guest_git "$VM1" "$PRIMARY" worktree list --porcelain
WT2=/absolute/guest/path/to/second-worktree
BR2=$(guest_git "$VM1" "$WT2" branch --show-current)
HEAD1=$(guest_git "$VM1" "$WT1" rev-parse HEAD)
HEAD2=$(guest_git "$VM1" "$WT2" rev-parse HEAD)
INDEX1=$(guest_git "$VM1" "$WT1" rev-parse --path-format=absolute --git-path index)
INDEX2=$(guest_git "$VM1" "$WT2" rev-parse --path-format=absolute --git-path index)
PRIMARY_INDEX=$(guest_git "$VM1" "$PRIMARY" rev-parse --path-format=absolute --git-path index)
test "$WT2" != "$PRIMARY" && test "$WT1" != "$WT2"
test -n "$BR2" && test "$BR2" != "$BASE" && test "$BR1" != "$BR2"
test "$HEAD1" != "$HEAD2" && test "$INDEX1" != "$INDEX2"
test "$INDEX1" != "$PRIMARY_INDEX" && test "$INDEX2" != "$PRIMARY_INDEX"
test "$(guest_git "$VM1" "$WT1" rev-parse HEAD^)" = "$FIRST"
test "$(guest_git "$VM1" "$WT2" rev-parse HEAD^)" = "$ORIGINAL"
test "$(guest_git "$VM1" "$WT1" show HEAD:shared.txt)" = alpha
test "$(guest_git "$VM1" "$WT2" show HEAD:shared.txt)" = beta
test "$(guest_git "$VM1" "$WT1" diff --name-only HEAD^ HEAD)" = shared.txt
test "$(guest_git "$VM1" "$WT2" diff --name-only HEAD^ HEAD)" = shared.txt
test -z "$(guest_git "$VM1" "$WT1" status --porcelain)"
test -z "$(guest_git "$VM1" "$WT2" status --porcelain)"
primary_at "$VM1" "$PRIMARY" "$ORIGINAL"
printf '%s %s %s\n' "$BR1" "$HEAD1" "$INDEX1" "$BR2" "$HEAD2" "$INDEX2"
```

Record both thread titles, revisions, branches, and the worktree inventory.

## ST-04 · Review extraction

```bash
STAGE="$RUN/staging/$P1"
git -C "$STAGE" remote get-url "sandbox-$VM1"
git -C "$STAGE" ls-remote "sandbox-$VM1" "refs/heads/$BR1" "refs/heads/$BR2"
candidate project review "$P1" "$BR1" --mode diff > "$RUN/first.diff"
candidate project review "$P1" "$BR2" --mode diff > "$RUN/second.diff"
candidate review list
test "$(git -C "$SRC" branch --show-current)" = "$BASE"
test "$(git -C "$SRC" rev-parse HEAD)" = "$ORIGINAL"
test -z "$(git -C "$SRC" status --porcelain)"
git -C "$SRC" diff --cached --exit-code
git -C "$SRC" for-each-ref --format='%(refname)' refs/heads
git -C "$SRC" remote -v
```

Inspect both `review.json` and `review.patch` files under
`"$RUN/reviews/$P1"`. The metadata must pair the expected branch with
`HEAD1` or `HEAD2` and use `ORIGINAL` as the checkout revision. The first
patch adds `first.txt` and changes `shared.txt` to `alpha`. The second
only changes `shared.txt` to `beta`. Confirm the authoritative checkout
has only the synthetic base branch and its only remote is local staging.

## ST-05 · Restart persistence

Finish the turns and exit any native agent sessions. Capture the current
inventory, stop T3, and use the snapshot-and-stop lifecycle command.

```bash
guest_git "$VM1" "$PRIMARY" worktree list --porcelain > "$RUN/before-restart.txt"
candidate t3 stop "$VM1"
candidate sandbox stop "$VM1" --yes
find "$RUN/state/$VM1" -name state.tar.gz -exec gzip -t {} \; -print
print_tunnel_command "$VM1" "$PORT1"
```

Paste the printed tunnel command into the second terminal and reopen T3.
Confirm the original conversations and their history appear.
Before starting another conversation, compare the inventory and commits.

```bash
guest_git "$VM1" "$PRIMARY" worktree list --porcelain > "$RUN/after-restart.txt"
diff -u "$RUN/before-restart.txt" "$RUN/after-restart.txt"
test "$(guest_git "$VM1" "$WT1" rev-parse HEAD)" = "$HEAD1"
test "$(guest_git "$VM1" "$WT2" rev-parse HEAD)" = "$HEAD2"
prefs "$VM1"
```

Submit a small commit in a new thread using the default workspace. Verify by
repeating the ST-02 inspection with a fresh marker and a new path and branch.
Confirm its parent is `ORIGINAL` and
`primary_at "$VM1" "$PRIMARY" "$ORIGINAL"` still passes. Save the new
thread's path and commit for ST-06.

## ST-06 · Synchronized base

```bash
printf 'updated base\n' > "$SRC/base-update.txt"
git -C "$SRC" add base-update.txt
git -C "$SRC" -c user.name='Smoke Test' -c user.email=smoke@example.invalid \
  -c commit.gpgSign=false commit -m 'Update smoke base'
UPDATED=$(git -C "$SRC" rev-parse HEAD)
candidate project sync "$P1"
test "$(git -C "$STAGE" rev-parse HEAD)" = "$UPDATED"
guest_git "$VM1" "$PRIMARY" fetch origin --no-tags
guest_git "$VM1" "$PRIMARY" merge --ff-only "origin/$BASE"
primary_at "$VM1" "$PRIMARY" "$UPDATED"
```

Start a fresh conversation on the updated `release/smoke` base with the
default workspace. Ask it to commit `after-sync.txt`. Save the inventory
and inspect as in ST-02, this time checking the new commit's parent is
`UPDATED` and its tree contains `base-update.txt`. Verify the old worktrees
still have their recorded branches and commits, and the primary is clean on
`UPDATED`.

## ST-07 · User override

In T3, open **Settings → Threads → New threads → Workspace**. Set the
environment's **Default workspace** to **Current checkout**. Stop T3 before
inspecting or reinstalling. Compare the complete settings file by digest
while stopped.

```bash
candidate t3 stop "$VM1"
prefs "$VM1"
settings_digest() {
  sbx exec --no-progress "$VM1" sh -c 'sha256sum "$HOME/.t3/userdata/settings.json"'
}
BEFORE=$(settings_digest)
candidate project init "$P1" --repo "$SRC" --provider generic
candidate t3 install "$VM1"
test "$(settings_digest)" = "$BEFORE"
prefs "$VM1"
guest_git "$VM1" "$PRIMARY" worktree list --porcelain > "$RUN/before-local.txt"
print_tunnel_command "$VM1" "$PORT1"
```

Expect `local` and the same digest for the whole file. Paste the printed
tunnel command into the second terminal, reopen T3, and start a fresh thread
without choosing a workspace. Ask it to commit `local.txt`
using the test identity. Verify `guest_git "$VM1" "$PRIMARY" show HEAD:local.txt`
shows the requested content and the primary branch is still `release/smoke`.
Compare the worktree paths and branches against `before-local.txt`. The
primary HEAD should advance, with no additional worktree.

## ST-08 · Clean reprovisioning

```bash
SRC2="$RUN/source-two"
make_repo "$SRC2"
ORIGINAL2=$(git -C "$SRC2" rev-parse HEAD)
candidate project init "$P2" --repo "$SRC2" --provider generic
sbx exec --no-progress "$VM2" /home/agent/.local/bin/t3 --version
prefs "$VM2"
PRIMARY2=$(sbx exec --no-progress "$VM2" git rev-parse --show-toplevel)
guest_git "$VM2" "$PRIMARY2" worktree list --porcelain
primary_at "$VM2" "$PRIMARY2" "$ORIGINAL2"
test ! -e "$SRC2/t3.json"
sbx exec --no-progress "$VM2" test ! -e "$PRIMARY2/t3.json"
print_tunnel_command "$VM2" "$PORT2"
```

Paste the printed tunnel command into a dedicated terminal. Repeat ST-02
using `VM2`, `PORT2`, `PRIMARY2` and `ORIGINAL2`. Pair with
the second environment and register its private clone. Expect a newly
created worktree and a clean primary on the second initial commit.

## ST-09 · Evidence and cleanup

For ST-01 through ST-09, record **passed**, **failed**, or **not executed**.
Include relevant sanitized command output, observed thread modes, worktree
and branch IDs, review and snapshot results, and the candidate revision.
Keep any failure artifacts until reviewed. Save sanitized output outside
`RUN` so it remains available after cleanup. If sending a ZIP of the
evidence directory, use `ditto -c -k --keepParent DIRECTORY ARCHIVE.zip`
and check with `unzip -l ARCHIVE.zip` that the archive contains the files.
Keep screenshots and raw T3 state private.

The resources are the two named VMs, two loopback tunnels and browser origins,
the private root printed in setup (including source, staging, settings, uv
environment, review data and snapshots), and the two unique records and
locks in the standard project registry. When results are accepted and you
are ready to delete the test resources, close the smoke tabs and tunnels.
Confirm the names and path match the inventory before executing cleanup.

```bash
printf '%s\n' "$VM1" "$VM2" "$RUN"
sbx ls -q
if [[ "$VM1" == codex-sbx-t3-smoke-*-one && "$VM2" == codex-sbx-t3-smoke-*-two &&
      "$VM1" == "codex-$P1" && "$VM2" == "codex-$P2" &&
      "$RUN" == */sbx-t3-smoke.* ]]; then
  sbx rm "$VM1" && sbx rm "$VM2" && sbx ls -q
fi
```

If a test VM is still running, finish its turns and stop it before removal.
After both names are absent and no smoke command is running, remove the
extra host state.

```bash
REGISTRY="$HOME/.local/share/sbx-tools/projects"
if [[ "$P1" == sbx-t3-smoke-*-one && "$P2" == sbx-t3-smoke-*-two &&
      "$RUN" == */sbx-t3-smoke.* ]]; then
  rm -f -- "$REGISTRY/$P1.json" "$REGISTRY/$P1.lock" "$REGISTRY/$P2.json" "$REGISTRY/$P2.lock"
  rm -r -- "$RUN"
fi
```

Verify both project records and the scratch directory are gone. Close the
private browser windows. Record cleanup as pending while retaining failure
artifacts.
