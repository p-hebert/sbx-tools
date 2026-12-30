"""Local-only Git fixtures for services that depend on repository semantics."""

import os

import pytest

from sbx_tools.core.process import run


@pytest.fixture
def local_git(monkeypatch, tmp_path):
    for name in os.environ.copy():
        if name.startswith("GIT_"):
            monkeypatch.delenv(name)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.invalid")

    def git(repo, *args):
        return run(
            "git", "-C", repo, *args, capture_output=True, text=True
        ).stdout.strip()

    return git


@pytest.fixture
def source(tmp_path, local_git):
    repo = tmp_path / "source"
    repo.mkdir()
    local_git(repo, "init", "--template=", "-b", "main")
    (repo / "file").write_text("base\n")
    local_git(repo, "add", "file")
    local_git(repo, "commit", "-m", "Base")
    return repo
