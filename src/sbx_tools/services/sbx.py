import json
import subprocess
from pathlib import Path

from ..core.process import run
from ..core.validation import require, validate_sandbox_name


def invoke(*args, **kw):
    """Run the host sbx CLI with checked argument-vector execution."""
    return run("sbx", *args, **kw)


def existing(name):
    """Inspect a validated sandbox name; fail if the sandbox does not exist."""
    invoke("inspect", validate_sandbox_name(name), stdout=subprocess.DEVNULL)


def start(name):
    """Start or attach to an existing sandbox in detached mode."""
    existing(name)
    invoke("run", "-d", "--name", name)


def inspect_project(name, repo, refs=None, expected_id=None):
    """Verify a project VM's identity and host mounts before reusing it.

    The sbx v0.57.0 inspect JSON reports source_repo_dir, workspace,
    host_mounts and runtime_mounts. Fail closed on absent or incompatible
    fields, an unexpected VM ID, a writable or extra host mount, or shared
    MCP server registrations. Return only the non-secret sandbox ID.
    """
    validate_sandbox_name(name)
    response = invoke(
        "inspect", name, "--format", "json", capture_output=True, text=True
    )
    info = json.loads(response.stdout)
    require(isinstance(info, dict), "Unexpected sbx inspect format")
    identity = info.get("id")
    require(isinstance(identity, str) and bool(identity), "Sandbox ID missing")
    require(
        info.get("name") == name and info.get("agent") == "codex",
        "Sandbox name or agent mismatch",
    )
    require(
        expected_id is None or identity == expected_id,
        "Sandbox ID changed; refusing to reuse a different VM",
    )

    source = str(Path(repo).resolve())
    require(
        info.get("workspace") == source and info.get("source_repo_dir") == source,
        "Sandbox workspace/source mismatch; inspect manually",
    )
    expected_mounts = {("/run/sandbox/source", source)}
    if refs is not None:
        expected_mounts.add(("/references", str(Path(refs).resolve())))

    mounts = info.get("host_mounts")
    require(isinstance(mounts, list), "Sandbox host mounts missing")
    actual_mounts = set()
    for mount in mounts:
        require(
            isinstance(mount, dict) and mount.get("read_only") is True,
            "Unexpected or writable host mount",
        )
        target, path = mount.get("container_target"), mount.get("host_path")
        require(
            isinstance(target, str) and isinstance(path, str), "Malformed host mount"
        )
        actual_mounts.add((target, path))

    require(
        len(mounts) == len(expected_mounts) and actual_mounts == expected_mounts,
        "Sandbox host mounts differ from the project record",
    )
    require(
        info.get("runtime_mounts") == [], "Unexpected runtime mounts; inspect manually"
    )
    require(
        info.get("mcp_mode") == "static" and info.get("mcp_servers") == [],
        "Unexpected MCP sharing; inspect manually",
    )
    return identity
