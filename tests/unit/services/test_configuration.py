"""Selection, validation and deployment of synthetic committed configuration."""

import hashlib
import io
import json
import stat
import subprocess
import tarfile
from unittest.mock import call, patch

import pytest

from sbx_tools.core.validation import Cancelled, ToolError
from sbx_tools.services import configuration as config


@pytest.fixture
def profile():
    return {
        "instructions": {"common": ["sandbox", "style"], "codex": ["python"]},
        "skills": {"common": ["shared"], "claude": ["writing"]},
        "mcp": ["docs", "tool"],
    }


@pytest.fixture
def registry():
    return {
        "servers": {
            "docs": {"transport": "http", "url": "https://example.invalid/docs"},
            "tool": {
                "transport": "stdio",
                "command": "python",
                "args": ["{server_dir}/app.py"],
                "source": "local",
            },
            "unused": {"transport": "stdio", "command": "unused"},
        }
    }


@pytest.fixture
def files(profile, registry):
    return {
        "profiles/default.json": json.dumps(profile).encode(),
        "instructions/sandbox.md": b"Shared\n",
        "instructions/runbooks/git.md": b"Local only",
        "instructions/style.md": b"Style",
        "instructions/python.md": b"Python",
        "skills/common/shared/SKILL.md": b"Shared skill",
        "skills/common/shared/data.txt": b"Extra",
        "skills/claude/writing/SKILL.md": b"Writing",
        "skills/codex/unselected/SKILL.md": b"Unused",
        "mcp/registry.json": json.dumps(registry).encode(),
        "mcp/servers/local/app.py": b"# Example",
        "mcp/servers/local/.gitkeep": b"",
        "mcp/servers/unused/extra": b"Unused",
    }


def write_files(root, files):
    for path, data in files.items():
        destination = root / path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)


def test_build_exports_only_selected_committed_content_when_worktree_changes(
    source, local_git, files, registry
):
    write_files(source, files)
    local_git(source, "add", ".")
    local_git(source, "commit", "-m", "Config")
    revision = local_git(source, "rev-parse", "HEAD")
    (source / "instructions/style.md").write_text("uncommitted")
    (source / "skills/common/shared/untracked").write_text("untracked")
    manifest, data = config.build(source, None, "codex-demo")
    expected = {
        "instructions/codex.md": b"Shared\n\nStyle\n\nPython",
        "instructions/claude.md": b"Shared\n\nStyle",
        "runbooks/git.md": b"Local only",
        "skills/codex/shared/SKILL.md": b"Shared skill",
        "skills/codex/shared/data.txt": b"Extra",
        "skills/claude/shared/SKILL.md": b"Shared skill",
        "skills/claude/shared/data.txt": b"Extra",
        "skills/claude/writing/SKILL.md": b"Writing",
        "servers/local/app.py": b"# Example",
    }
    assert manifest == {
        "instruction_mode": "override-v3",
        "revision": revision,
        "profile": "default",
        "skills": {"codex": ["shared"], "claude": ["shared", "writing"]},
        "servers": {
            "ai-config-docs": registry["servers"]["docs"],
            "ai-config-tool": registry["servers"]["tool"],
        },
        "files": {
            name: hashlib.sha256(content).hexdigest()
            for name, content in expected.items()
        },
    }
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        assert archive.getnames() == sorted([*expected, "manifest.json"])
        assert all(m.isfile() and m.mode == 0o600 for m in archive)
        assert json.load(archive.extractfile("manifest.json")) == manifest
        assert {name: archive.extractfile(name).read() for name in expected} == expected


@pytest.mark.parametrize(
    ("entry", "reason"),
    [
        ("link", "Non-regular committed entry"),
        ("auth.json", "Potentially sensitive"),
        ("too-large", "Committed configuration exceeds"),
    ],
)
def test_committed_refuses_unsafe_entries_when_reading_head(
    source, local_git, entry, reason, monkeypatch
):
    if entry == "link":
        (source / entry).symlink_to("file")
    else:
        (source / entry).write_bytes(b"synthetic")
    if entry == "too-large":
        monkeypatch.setattr(config, "MAX_CONFIG_BYTES", 10)
    local_git(source, "add", entry)
    local_git(source, "commit", "-m", "Invalid")
    with pytest.raises(ValueError, match=reason):
        config.committed(source)


def test_build_refuses_expansion_when_payload_budget_exceeded(
    files, tmp_path, monkeypatch
):
    monkeypatch.setattr(config, "MAX_PAYLOAD_BYTES", sum(map(len, files.values())))
    with (
        patch.object(config, "committed", return_value=("abc", files)),
        pytest.raises(ValueError, match="Compiled configuration exceeds"),
    ):
        config.build(tmp_path, None, "demo")


def test_select_profile_prefers_request_over_sandbox_when_both_exist(files, profile):
    custom = {"instructions": {}, "skills": {}, "mcp": []}
    files["profiles/demo.json"] = json.dumps(custom).encode()
    assert config.select_profile(files, None, "claude-demo") == ("demo", custom)
    assert config.select_profile(files, "default", "claude-demo") == (
        "default",
        profile,
    )
    with pytest.raises(
        ValueError, match="Missing committed file: profiles/missing.json"
    ):
        config.select_profile(files, "missing", "claude-demo")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"extra": True}, "Profile fields"),
        ({"skills": {"other": []}}, "Invalid profile skills"),
        ({"instructions": []}, "Invalid profile instructions"),
    ],
)
def test_select_profile_refuses_invalid_schema_when_profile_present(
    files, profile, changes, reason
):
    files["profiles/demo.json"] = json.dumps(profile | changes).encode()
    with pytest.raises(ValueError, match=reason):
        config.select_profile(files, None, "codex-demo")


@pytest.mark.parametrize(
    ("path", "reason"),
    [
        ("instructions/sandbox.md", "Missing shared sandbox instructions"),
        ("instructions/runbooks/git.md", "No committed runbooks"),
        ("instructions/python.md", "Missing instructions/python.md"),
        ("skills/claude/writing/SKILL.md", "Missing skills/claude/writing/SKILL.md"),
    ],
)
def test_build_refuses_incomplete_profile_when_required_file_missing(
    files, path, reason, tmp_path
):
    del files[path]
    with (
        patch.object(config, "committed", return_value=("abc", files)),
        pytest.raises(ValueError, match=reason),
    ):
        config.build(tmp_path, None, "demo")


@pytest.mark.parametrize("conflict", ["duplicate", "marker"])
def test_provider_config_rejects_ambiguous_content_when_assembling(
    files, profile, conflict
):
    if conflict == "duplicate":
        profile["skills"]["codex"] = ["shared"]
        files["skills/codex/shared/SKILL.md"] = b"Duplicate"
        reason = "Duplicate skill shared for codex"
    else:
        files["instructions/style.md"] = b"<!-- sbx-config: marker -->"
        reason = "reserved marker"
    with pytest.raises(ValueError, match=reason):
        config.collect_provider_config(
            files, profile, {}, "instructions/sandbox.md", "Shared"
        )


@pytest.mark.parametrize(
    "url",
    [
        "http://example.invalid",
        "https:///missing",
        "https://user@example.invalid",
        "https://example.invalid/?q=value",
        "https://example.invalid/#section",
    ],
    ids=["http", "no-host", "userinfo", "query", "fragment"],
)
def test_mcp_rejects_unsafe_urls_when_http_selected(files, registry, url):
    registry["servers"]["docs"]["url"] = url
    files["mcp/registry.json"] = json.dumps(registry).encode()
    with pytest.raises(ValueError, match="require an HTTPS URL"):
        config.collect_mcp_servers(files, {"mcp": ["docs"]}, {})


@pytest.mark.parametrize(
    ("spec", "reason"),
    [
        (None, "Unknown MCP server"),
        ({"command": "tool", "env": {}}, "unsupported transport or fields"),
        ({"command": ""}, "invalid command/args"),
        ({"command": "tool", "args": [1]}, "invalid command/args"),
        ({"command": "tool", "source": "missing"}, "missing source directory"),
        ({"command": "{server_dir}/run"}, "server_dir requires source"),
    ],
    ids=["unknown", "extra", "empty", "invalid-arg", "missing-source", "unbound-path"],
)
def test_mcp_rejects_invalid_stdio_when_selected(files, spec, reason):
    entry = {"transport": "stdio", **spec} if spec else None
    files["mcp/registry.json"] = json.dumps({"servers": {"tool": entry}}).encode()
    payload = {}
    with pytest.raises(ValueError, match=reason):
        config.collect_mcp_servers(files, {"mcp": ["tool"]}, payload)
    assert payload == {}


@pytest.mark.parametrize(
    "registry", [{}, {"servers": []}], ids=["missing", "not-mapping"]
)
def test_mcp_requires_server_mapping_when_registry_malformed(files, registry):
    files["mcp/registry.json"] = json.dumps(registry).encode()
    with pytest.raises(ValueError, match="Invalid MCP registry"):
        config.collect_mcp_servers(files, {"mcp": []}, {})


@pytest.fixture
def deployment(settings):
    settings.raw = {"projects": {"app": {"config_profile": "work"}}}
    manifest = {
        "revision": "abcd",
        "profile": "work",
        "servers": {},
        "skills": {"codex": ["demo"]},
    }
    with (
        patch.object(
            config, "build", autospec=True, return_value=(manifest, b"archive")
        ) as build,
        patch.object(config, "execute", autospec=True) as execute,
    ):
        yield build, execute


@pytest.mark.parametrize(
    ("review", "force", "mode", "policy"),
    [
        (True, False, "review", "safe"),
        (False, False, "apply", "safe"),
        (False, True, "apply", "replace"),
    ],
    ids=["review", "apply", "replace"],
)
def test_sync_transmits_selected_mode_and_payload_when_permitted(
    settings, deployment, review, force, mode, policy
):
    build, execute = deployment
    with patch("builtins.input", return_value="yes") as prompt:
        config.sync(settings, "codex-app", review=review, force=force)
    assert prompt.call_count == (0 if review else 1)
    build.assert_called_once_with(settings.config_root, "work", "codex-app")
    helper = (config.GUEST / "config-deploy.py").read_text()
    assert execute.call_args_list == [
        call("sbx", "inspect", "codex-app", stdout=subprocess.DEVNULL),
        call(
            "sbx",
            "exec",
            "-i",
            "codex-app",
            "python3",
            "-c",
            helper,
            mode,
            policy,
            input=b"archive",
        ),
    ]


def test_sync_never_contacts_guest_when_forced_replacement_declined(
    settings, deployment
):
    _, execute = deployment
    with (
        patch("builtins.input", return_value="no"),
        pytest.raises(Cancelled, match="^Cancelled$"),
    ):
        config.sync(settings, "codex-app", force=True)
    execute.assert_not_called()


@pytest.fixture
def starter(tmp_path, files):
    root = tmp_path / "starter"
    write_files(root, files)
    return root


def test_init_creates_uncommitted_private_checkout_when_destination_absent(
    settings, starter, local_git
):
    config.init(settings, starter=starter)
    root = settings.config_root
    assert stat.S_IMODE(root.stat().st_mode) == 0o700
    assert (root / "instructions/sandbox.md").read_bytes() == b"Shared\n"
    assert local_git(root, "branch", "--show-current") == "main"
    assert local_git(root, "remote") == ""
    assert local_git(root, "ls-files") == ""
    (root / "instructions/sandbox.md").write_text("user edits")
    with pytest.raises(ToolError, match="Destination already exists"):
        config.init(settings, starter=starter)
    assert (root / "instructions/sandbox.md").read_text() == "user edits"


@pytest.mark.parametrize(
    ("entry", "reason"),
    [("link", "symlink not allowed"), (".env", "Unsafe template entry")],
)
def test_init_refuses_unsafe_starter_before_writing_when_entry_invalid(
    settings, starter, entry, reason
):
    if entry == "link":
        (starter / entry).symlink_to("profiles")
    else:
        (starter / entry).write_text("example")
    with pytest.raises(ToolError, match=reason):
        config.init(settings, starter=starter)
    assert not settings.config_root.exists()


def test_upgrade_only_adds_missing_guidance_when_repeated(
    settings, source, starter, local_git
):
    write_files(
        source,
        {"profiles/default.json": b"custom", "instructions/sandbox.md": b"Shared\n"},
    )
    original = source / "instructions/sandbox.md"
    inode = original.stat().st_ino
    for _ in range(2):
        config.upgrade(settings, source, starter)
    assert original.stat().st_ino == inode
    assert (source / "instructions/runbooks/git.md").read_bytes() == b"Local only"
    assert (source / "profiles/default.json").read_bytes() == b"custom"
    assert not (source / "skills").exists()
    assert local_git(source, "ls-files") == "file"


@pytest.mark.parametrize("problem", ["divergent", "symlink"])
def test_upgrade_writes_nothing_when_later_runbook_is_unsafe(
    settings, source, starter, problem, tmp_path
):
    write_files(source, {"profiles/default.json": b"custom"})
    if problem == "divergent":
        write_files(source, {"instructions/runbooks/git.md": b"changed"})
        reason = "Existing divergent files"
    else:
        (source / "instructions").mkdir()
        (source / "instructions/runbooks").symlink_to(tmp_path)
        reason = "Unsafe parent"
    with pytest.raises(ToolError, match=reason):
        config.upgrade(settings, source, starter)
    assert not (source / "instructions/sandbox.md").exists()
    assert not (tmp_path / "git.md").exists()
    if problem == "divergent":
        assert (source / "instructions/runbooks/git.md").read_bytes() == b"changed"


def test_mcp_keeps_plain_stdio_command_when_no_source_requested(files):
    spec = {"transport": "stdio", "command": "example", "args": ["--quiet"]}
    files["mcp/registry.json"] = json.dumps({"servers": {"demo": spec}}).encode()
    payload = {}
    servers = config.collect_mcp_servers(files, {"mcp": ["demo"]}, payload)
    assert servers == {"ai-config-demo": spec}
    assert payload == {}
