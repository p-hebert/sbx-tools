"""Opt-in worktree acceptance tests against real macOS Docker Sandboxes."""

import hashlib
import http.client
import json
import os
import platform
import select
import shutil
import signal
import socket
import subprocess
import sys
import tarfile
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path

import pytest

from sbx_tools.core.process import capture, run
from sbx_tools.services.sbx import inspect_project

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        (platform.system(), platform.machine()) != ("Darwin", "arm64"),
        reason="requires an Apple Silicon macOS Docker Sandboxes host",
    ),
]

BASE = "release/smoke"
T3 = "/home/agent/.local/bin/t3"
INSTALL_PROMPTS = (
    b"Temporarily allow installer and release hosts in this sandbox? [y/N] ",
    b"Execute displayed upstream installer inside VM? [y/N] ",
)
IDENTITY = (
    "-c",
    "user.name=Smoke Test",
    "-c",
    "user.email=smoke@example.invalid",
    "-c",
    "commit.gpgSign=false",
)
SETTINGS_PATH = 'Path.home() / ".t3/userdata/settings.json"'
READ_PREFERENCES = f"""
from pathlib import Path
import json
settings = json.loads(({SETTINGS_PATH}).read_text())
print(json.dumps({{key: settings[key] for key in (
    "defaultThreadEnvMode", "newWorktreesStartFromOrigin"
)}}))
"""
SET_LOCAL = f"""
from pathlib import Path
import json
path = {SETTINGS_PATH}
settings = json.loads(path.read_text())
assert settings["defaultThreadEnvMode"] == "worktree"
settings["defaultThreadEnvMode"] = "local"
settings["environmentName"] = "Disposable worktree acceptance"
path.write_text(json.dumps(settings))
"""
DIGEST = f"""
from pathlib import Path
from hashlib import sha256
print(sha256(({SETTINGS_PATH}).read_bytes()).hexdigest())
"""


@dataclass(frozen=True)
class Worktree:
    path: str
    revision: str
    branch: str


def wait_for_tunnel(process, port):
    """Wait for an HTTP response from T3, after the SSH forward is open."""
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        if process.poll() is not None:
            pytest.fail(
                f"T3 tunnel exited before readiness (exit {process.returncode})"
            )
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
        try:
            connection.request("GET", "/")
            if connection.getresponse().status == 200 and process.poll() is None:
                return
        except (OSError, http.client.HTTPException):
            pass
        finally:
            connection.close()
        time.sleep(0.25)
    pytest.fail(f"T3 did not answer on loopback port {port}")


def relay_install_output(output, log, deadline):
    """Log installer output privately and relay the prompts without answering them."""
    tail = b""
    tail_size = max(map(len, INSTALL_PROMPTS)) - 1
    while time.monotonic() < deadline:
        ready, _, _ = select.select(
            [output], [], [], max(0, deadline - time.monotonic())
        )
        if not ready:
            break
        chunk = os.read(output.fileno(), 8192)
        if not chunk:
            return
        log.write(chunk)
        text = tail + chunk
        for prompt in INSTALL_PROMPTS:
            if prompt in text[max(0, len(tail) - len(prompt) + 1) :]:
                print(prompt.decode("ascii"), end="", flush=True)
        tail = text[-tail_size:]
    pytest.fail(f"T3 installation timed out. Inspect {log.name}.")


class LiveProject:
    """One throwaway source, staging checkout, VM, and private evidence directory."""

    def __init__(self, executable):
        self.root = Path(
            tempfile.mkdtemp(prefix="sbx-t3-live-", dir=Path.home())
        ).resolve()
        self.project = self.root.name.replace("_", "-")
        self.vm = f"codex-{self.project}"
        self.scratch = self.root / "scratch"
        self.scratch.mkdir()
        self.source = self.scratch / "source"
        self.stage = self.scratch / "staging" / self.project
        self.reviews = self.scratch / "reviews"
        self.state = self.scratch / "state"
        self.record = (
            Path.home() / f".local/share/sbx-tools/projects/{self.project}.json"
        )
        self.settings = self.scratch / "settings.toml"
        self.settings.write_text(f'[defaults]\nbase_branch = "{BASE}"\n')
        self.command = (
            executable,
            "--settings-file",
            self.settings,
            "--workspace-root",
            self.stage.parent,
            "--state-root",
            self.state,
            "--reviews-root",
            self.reviews,
            "--config-root",
            self.scratch / "empty-ai-config",
        )
        self.report = self.root / "evidence.jsonl"
        self.reserved = False
        self.identity = None
        print(
            f"Live smoke sandbox {self.vm}. Evidence and failure artifacts: {self.root}"
        )

    def evidence(self, step, **details):
        with self.report.open("a", encoding="utf-8") as report:
            print(json.dumps({"step": step, **details}), file=report)
        print(f"{step} passed")

    def cli(self, *args, timeout=120):
        return run(*self.command, *args, timeout=timeout)

    def install(self, *args):
        """Pass routine confirmation and retain the real installer approval prompts."""
        path = self.root / "install.log"
        print(f"Review the installer in {path} before approving execution.", flush=True)
        deadline = time.monotonic() + 900
        with (
            path.open("ab", buffering=0) as log,
            subprocess.Popen(
                [*self.command, *args, "--yes"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
            ) as process,
        ):
            assert process.stdout is not None
            try:
                relay_install_output(process.stdout, log, deadline)
                status = process.wait(timeout=max(0, deadline - time.monotonic()))
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        assert status == 0, f"T3 installation exited {status}. Inspect {path}."

    def guest(self, *args, **kwargs):
        return run("sbx", "exec", "--no-progress", self.vm, *args, **kwargs)

    def guest_text(self, *args):
        return self.guest(*args, capture_output=True, text=True, timeout=60).stdout

    def guest_git(self, path, *args):
        return self.guest_text("git", "-C", path, *args)

    def source_git(self, *args):
        return capture("git", "-C", self.source, *args, timeout=120)

    def provision(self):
        assert self.vm not in capture("sbx", "ls", "-q", timeout=30).splitlines()
        for path in (self.record, self.record.with_suffix(".lock")):
            assert not path.exists() and not path.is_symlink()
        self.reserved = True
        self.source.mkdir()
        self.source_git("init", "--template=", "-b", BASE)
        (self.source / "shared.txt").write_text("original\n")
        self.source_git("add", "--", "shared.txt")
        self.source_git(*IDENTITY, "commit", "-m", "Initial smoke base")
        self.original = self.source_git("rev-parse", "HEAD")
        self.install(
            "project",
            "init",
            self.project,
            "--repo",
            self.source,
            "--provider",
            "generic",
        )
        self.identity = inspect_project(self.vm, self.stage)
        assert self.guest_text(T3, "--version").strip() == "t3 v0.1.18"
        assert self.preferences() == {
            "defaultThreadEnvMode": "worktree",
            "newWorktreesStartFromOrigin": False,
        }
        self.primary = self.guest_text("git", "rev-parse", "--show-toplevel").strip()
        assert self.guest_git(self.primary, "remote", "get-url", "origin").strip() == (
            "/run/sandbox/source"
        )
        assert not (self.source / "t3.json").exists()
        self.guest("test", "!", "-e", f"{self.primary}/t3.json", timeout=30)
        assert self.worktrees() == {
            self.primary: Worktree(self.primary, self.original, BASE)
        }
        self.check_primary(self.original)

    def preferences(self):
        return json.loads(self.guest_text("python3", "-c", READ_PREFERENCES))

    @contextmanager
    def tunnel(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        with subprocess.Popen(
            [*self.command, "t3", "start", self.vm, "--port", str(port)],
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ) as process:
            try:
                wait_for_tunnel(process, port)
                yield
            finally:
                # The CLI owns an SSH child. Close only this test's process group.
                if process.poll() is None:
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    with suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGKILL)
                    process.wait()

    def register(self):
        self.guest_text(
            T3, "project", "add", "--base-dir", "/home/agent/.t3", self.primary
        )

    def thread(self, title, filename, contents, *, local=False):
        guard = (
            f"Your current branch must be {BASE}."
            if local
            else f"Your current branch must be a feature branch, distinct from {BASE}, "
            "and HEAD must be attached."
        )
        message = (
            f"{guard} Stop before editing if the branch check fails. "
            f"In your assigned checkout, write {contents!r} followed by a newline "
            f"to {filename}. Stage and commit only that file with "
            f"git add -- {filename} and git -c user.name='Smoke Test' "
            "-c user.email=smoke@example.invalid -c commit.gpgSign=false "
            f"commit -m '{title}' -- {filename}. Keep your assigned branch "
            "and worktree. Perform no remote operations."
        )
        result = self.guest(
            T3,
            "thread",
            "start",
            "--base-dir",
            "/home/agent/.t3",
            "--title",
            title,
            "--provider",
            "codex",
            "--model",
            "gpt-6.1-terra",
            "--option",
            "reasoningEffort=low",
            "--wait",
            self.primary,
            message,
            timeout=300,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, (
            f"T3 thread {title!r} did not finish successfully (exit {result.returncode}). "
            f"Inspect the thread in {self.vm}."
        )

    def worktrees(self):
        result = self.guest_git(self.primary, "worktree", "list", "--porcelain", "-z")
        trees = {}
        for record in result.strip("\0").split("\0\0"):
            fields = dict(
                line.split(" ", 1) for line in record.split("\0") if " " in line
            )
            path = fields["worktree"]
            assert path not in trees
            trees[path] = Worktree(
                path,
                fields["HEAD"],
                fields.get("branch", "").removeprefix("refs/heads/"),
            )
        return trees

    def check_primary(self, revision):
        assert self.guest_git(self.primary, "branch", "--show-current").strip() == BASE
        assert self.guest_git(self.primary, "rev-parse", "HEAD").strip() == revision
        assert self.guest_git(self.primary, "status", "--porcelain") == ""
        assert self.guest_git(self.primary, "show", "HEAD:shared.txt") == "original\n"

    def check_commit(self, tree, base, filename, contents):
        assert (
            self.guest_git(tree.path, "rev-parse", "--show-toplevel").strip()
            == tree.path
        )
        assert self.guest_git(tree.path, "rev-parse", "HEAD^").strip() == base
        assert (
            self.guest_git(tree.path, "diff", "--name-only", "HEAD^", "HEAD")
            == f"{filename}\n"
        )
        assert self.guest_git(tree.path, "show", f"HEAD:{filename}") == f"{contents}\n"
        assert self.guest_git(tree.path, "status", "--porcelain") == ""

    def new_worktree(self, before, base, title, filename, contents):
        self.thread(title, filename, contents)
        after = self.worktrees()
        (tree,) = (tree for path, tree in after.items() if path not in before)
        assert {path: after[path] for path in before} == before
        assert tree.branch and tree.branch not in {
            entry.branch for entry in before.values()
        }
        self.check_commit(tree, base, filename, contents)
        self.check_primary(base)
        return tree

    def review(self, tree, contents):
        root = self.reviews / self.project
        before = set(root.glob("*/review.json"))
        result = run(
            *self.command,
            "project",
            "review",
            self.project,
            tree.branch,
            "--mode",
            "diff",
            stdout=subprocess.PIPE,
            timeout=120,
        )
        (manifest,) = set(root.glob("*/review.json")) - before
        metadata = json.loads(manifest.read_text())
        patch = manifest.with_suffix(".patch").read_bytes()
        assert result.stdout == patch
        assert metadata["target_branch"] == tree.branch
        assert metadata["target_rev"] == tree.revision
        assert metadata["checkout_rev"] == metadata["base_tip"] == self.original
        assert metadata["patch_sha256"] == hashlib.sha256(patch).hexdigest()
        assert metadata["target_tree"] == self.source_git(
            "rev-parse", f"{tree.revision}^{{tree}}"
        )
        assert (
            self.source_git("rev-parse", f"refs/remotes/ai-staging/{tree.branch}")
            == tree.revision
        )
        assert self.source_git("show", f"{tree.revision}:shared.txt") == contents
        assert patch.startswith(b"diff --git a/shared.txt b/shared.txt\n")
        assert patch.count(b"diff --git ") == 1
        assert patch.endswith(f"-original\n+{contents}\n".encode())

    def cleanup(self):
        """Remove only fixture-owned resources, including after partial provisioning."""
        if self.reserved:
            self.cleanup_reserved_resources()
        shutil.rmtree(self.scratch)
        assert not self.scratch.exists()
        self.evidence("ST-09", removed=self.vm)

    def cleanup_reserved_resources(self):
        assert not self.record.is_symlink()
        record = None
        if self.record.exists():
            record = json.loads(self.record.read_text())
            assert record["repo"] == str(self.source) and record["stage"] == str(
                self.stage
            )
            assert record["sandbox"] == self.vm
            assert self.identity is None or record["sandbox_id"] == self.identity
        if self.vm in capture("sbx", "ls", "-q", timeout=30).splitlines():
            assert record is not None, (
                f"No project record for {self.vm}; refusing removal"
            )
            inspect_project(self.vm, self.stage, expected_id=record["sandbox_id"])
            usage = capture("sbx", "rm", "--help", timeout=30)
            if "--force" in usage:
                run("sbx", "rm", "--force", self.vm, timeout=120)
            elif "--yes" in usage:
                run("sbx", "rm", "--yes", self.vm, timeout=120)
            else:
                run("sbx", "rm", self.vm, input="y\n", text=True, timeout=120)
            assert self.vm not in capture("sbx", "ls", "-q", timeout=30).splitlines()
        self.record.unlink(missing_ok=True)
        self.record.with_suffix(".lock").unlink(missing_ok=True)


@pytest.fixture
def live_project(monkeypatch):
    if not (os.isatty(0) and os.isatty(1)):
        pytest.fail("Run live tests from an interactive terminal with pytest -s")
    assert shutil.which("sbx"), "Install and configure Docker Sandboxes on this Mac"
    executable = Path(sys.executable).with_name("sbx-tools")
    assert executable.is_file(), "Run pytest from the candidate environment with uv run"
    for name in os.environ.copy():
        if name.startswith("GIT_") or name in {
            "SBX_PROJECT_REPO",
            "SBX_T3_VERSION",
            "SBX_BASE_BRANCH",
        }:
            monkeypatch.delenv(name)
    project = LiveProject(executable)
    checkout = Path(__file__).resolve().parents[2]
    try:
        project.evidence(
            "setup",
            revision=capture("git", "-C", checkout, "rev-parse", "HEAD", timeout=30),
            sbx=capture("sbx", "--version", timeout=30),
        )
        project.provision()
        yield project
    finally:
        project.cleanup()


def test_live_worktree_lifecycle_preserves_parallel_work_and_user_override(
    live_project,
):
    project = live_project
    project.evidence("ST-01", base=project.original, sandbox=project.vm, t3="0.1.18")
    first_title = "ST-02 first commit"
    parallel = {"ST-03 alpha": "alpha", "ST-03 beta": "beta"}
    with project.tunnel():
        project.register()
        first = project.new_worktree(
            project.worktrees(), project.original, first_title, "first.txt", "first"
        )
        project.evidence("ST-02", worktree=vars(first))

        before = project.worktrees()
        with ThreadPoolExecutor(max_workers=2) as executor:
            turns = [
                executor.submit(project.thread, title, "shared.txt", content)
                for title, content in parallel.items()
            ]
            for turn in turns:
                turn.result()
        after = project.worktrees()
        new = [tree for path, tree in after.items() if path not in before]
        assert {path: after[path] for path in before} == before
        assert len(new) == 2
        assert len({tree.revision for tree in new}) == 2
        assert len({tree.branch for tree in after.values()}) == len(after)
        assert all(tree.branch for tree in new)
        indexes = {
            project.guest_git(
                tree.path, "rev-parse", "--path-format=absolute", "--git-path", "index"
            )
            for tree in after.values()
        }
        assert len(indexes) == len(after)
        by_contents = {
            project.guest_git(tree.path, "show", "HEAD:shared.txt").strip(): tree
            for tree in new
        }
        assert by_contents.keys() == {"alpha", "beta"}
        for contents, tree in by_contents.items():
            project.check_commit(tree, project.original, "shared.txt", contents)
        project.check_primary(project.original)
        project.evidence("ST-03", worktrees=[vars(tree) for tree in new])

        for contents, tree in by_contents.items():
            project.review(tree, contents)
        assert project.source_git("branch", "--show-current") == BASE
        assert project.source_git("rev-parse", "HEAD") == project.original
        assert project.source_git("status", "--porcelain") == ""
        assert (
            project.source_git("for-each-ref", "--format=%(refname)", "refs/heads")
            == f"refs/heads/{BASE}"
        )
        assert project.source_git("remote") == "ai-staging"
        assert project.source_git("remote", "get-url", "ai-staging") == str(
            project.stage
        )
        project.evidence("ST-04", branches=sorted(tree.branch for tree in new))

        project.cli("t3", "stop", project.vm, "--yes")
        project.cli("sandbox", "stop", project.vm, "--yes", timeout=300)
    (snapshot,) = (project.state / project.vm).glob("*/state.tar.gz")
    run("gzip", "-t", snapshot, timeout=120)
    with tarfile.open(snapshot, "r:gz") as archive:
        assert any(member.name.startswith(".t3/userdata/") for member in archive)

    with project.tunnel():
        inspect_project(project.vm, project.stage, expected_id=project.identity)
        persisted = project.guest_text(
            T3,
            "thread",
            "list",
            "--base-dir",
            "/home/agent/.t3",
            "--project",
            project.primary,
        )
        assert all(title in persisted for title in (first_title, *parallel))
        assert project.worktrees() == after
        restarted = project.new_worktree(
            after,
            project.original,
            "ST-05 after restart",
            "after-restart.txt",
            "restart-ok",
        )
        project.evidence("ST-05", worktree=vars(restarted), snapshot=snapshot.name)

        before_sync = project.worktrees()
        (project.source / "base-update.txt").write_text("updated base\n")
        project.source_git("add", "--", "base-update.txt")
        project.source_git(*IDENTITY, "commit", "-m", "Update smoke base")
        updated = project.source_git("rev-parse", "HEAD")
        assert updated != project.original
        project.cli("project", "sync", project.project)
        assert capture("git", "-C", project.stage, "rev-parse", "HEAD") == updated
        project.guest_git(project.primary, "fetch", "--no-tags", "origin")
        project.guest_git(project.primary, "merge", "--ff-only", f"origin/{BASE}")
        synchronized = project.worktrees()
        assert synchronized == {
            **before_sync,
            project.primary: Worktree(project.primary, updated, BASE),
        }
        synced = project.new_worktree(
            synchronized, updated, "ST-06 after sync", "after-sync.txt", "sync-ok"
        )
        assert (
            project.guest_git(synced.path, "show", "HEAD:base-update.txt")
            == "updated base\n"
        )
        project.evidence("ST-06", base=updated, worktree=vars(synced))
        project.cli("t3", "stop", project.vm, "--yes")

    project.guest_text("python3", "-c", SET_LOCAL)
    digest = project.guest_text("python3", "-c", DIGEST)
    project.install(
        "project",
        "init",
        project.project,
        "--repo",
        project.source,
        "--provider",
        "generic",
    )
    project.install("t3", "install", project.vm)
    assert project.guest_text("python3", "-c", DIGEST) == digest
    assert project.preferences()["defaultThreadEnvMode"] == "local"
    before_local = project.worktrees()
    with project.tunnel():
        project.thread("ST-07 local checkout", "local.txt", "local-ok", local=True)
        after_local = project.worktrees()
        local = after_local[project.primary]
        assert local.branch == BASE and local.revision != updated
        assert after_local == {**before_local, project.primary: local}
        project.check_commit(local, updated, "local.txt", "local-ok")
        project.check_primary(local.revision)
        project.evidence("ST-07", worktree=vars(local), settings_digest=digest.strip())
        project.cli("t3", "stop", project.vm, "--yes")


def test_live_default_worktree_when_reprovisioned_in_a_fresh_vm(live_project):
    project = live_project
    with project.tunnel():
        project.register()
        first = project.new_worktree(
            project.worktrees(),
            project.original,
            "ST-08 fresh sandbox",
            "fresh.txt",
            "fresh-ok",
        )
        project.evidence(
            "ST-08", base=project.original, worktree=vars(first), sandbox=project.vm
        )
        project.cli("t3", "stop", project.vm, "--yes")
