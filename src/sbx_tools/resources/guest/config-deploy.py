"""Guest-side deployment. Runs from host-delivered source, not a guest copy."""

import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import uuid
from pathlib import Path, PurePosixPath

logger = logging.getLogger(__name__)

# This helper runs in a dedicated guest process, not the host.
# Private deployment records and native configuration must not be group-readable.
os.umask(0o077)
# Keep synchronized with MAX_PAYLOAD_BYTES in the host compiler.
# Includes manifest and duplicated provider resources.
MAX_PAYLOAD_BYTES = 40 * 1024 * 1024
home = Path.home()
root = home / ".local/share/sbx-tools/config-managed"
current = root / "current"
statefile = root / "managed.json"
providers = ("codex", "claude")
dirs = {"codex": home / ".agents/skills", "claude": home / ".claude/skills"}
instructions = {
    "codex": home / ".codex/AGENTS.md",
    "claude": home / ".claude/CLAUDE.md",
}
override = home / ".codex/AGENTS.override.md"
cfg = {"codex": home / ".codex/config.toml", "claude": home / ".claude.json"}
begin = "<!-- sbx-config:begin -->"
end = "<!-- sbx-config:end -->"
pattern = re.compile(
    r"(?m)^" + re.escape(begin) + r"\n.*?^" + re.escape(end) + r"(?:\n|$)", re.DOTALL
)


def check(ok, message):
    """Raise a deployment refusal when a precondition fails."""
    if not ok:
        raise ValueError(message)


def exists(path):
    """Return whether a path exists, including a broken symlink."""
    return path.exists() or path.is_symlink()


def plain(path):
    """Reject symlinks and non-regular existing files before managed reads/writes."""
    check(
        not path.is_symlink() and (not path.exists() or path.is_file()),
        f"Refusing nonregular file: {path}",
    )


def read(path):
    """Return existing regular file bytes or None for a missing file."""
    plain(path)
    return path.read_bytes() if path.exists() else None


def atomic(path, data):
    """Replace a regular file using a private sibling temporary file, or delete when data is None."""
    plain(path)
    if data is None:
        if path.exists():
            path.unlink()

        return

    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_file = tempfile.mkstemp(prefix=".sbx-config-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)

        os.replace(temporary_file, path)
    finally:
        if os.path.exists(temporary_file):
            os.unlink(temporary_file)


def load_archive():
    """Read the host payload from stdin, reject unsafe entries and verify the manifest hashes."""
    data = {}
    # Read sequentially from the host pipe; do not buffer the compressed archive.
    with tarfile.open(fileobj=sys.stdin.buffer, mode="r|gz") as archive_file:
        total = 0
        for member in archive_file:
            path = PurePosixPath(member.name)
            check(
                member.isfile()
                and not path.is_absolute()
                and ".." not in path.parts
                and member.name not in data,
                "Unsafe archive",
            )
            total += member.size
            check(total <= MAX_PAYLOAD_BYTES, "Compiled configuration exceeds 40 MiB")
            data[member.name] = archive_file.extractfile(member).read()

    manifest = json.loads(data.pop("manifest.json"))
    check(
        manifest.get("instruction_mode") == "override-v3",
        "Use v3 host and guest helpers together",
    )
    check(
        {path: hashlib.sha256(content).hexdigest() for path, content in data.items()}
        == manifest["files"],
        "Archive hash mismatch",
    )
    return manifest, data


def load_state():
    """Read the prior managed deployment record and check that its release pointer still matches."""
    raw = read(statefile)
    if raw is None:
        check(not exists(current), "Unmanaged current release exists; inspect manually")
        return None

    state = json.loads(raw)
    check(
        current.is_symlink() and os.readlink(current) == state["release"],
        "Managed current pointer changed; inspect manually",
    )
    return state


def link(provider, name):
    """Return the native provider skill symlink path."""
    return dirs[provider] / name


def link_target(provider, name):
    """Return the path through the current release pointer for a managed skill."""
    return str(current / "skills" / provider / name)


def instruction_block(provider):
    """Find the single managed instruction block, refusing malformed or duplicate markers."""
    raw = (read(instructions[provider]) or b"").decode("utf-8")
    matches = list(pattern.finditer(raw))
    check(
        raw.count(begin) == len(matches) == raw.count(end) and len(matches) <= 1,
        f"Malformed instruction markers in {instructions[provider]}",
    )
    return raw, matches[0] if matches else None


def make_block(content):
    """Wrap instruction text in the managed Claude-compatible block markers."""
    return begin + "\n" + content.decode().strip() + "\n" + end + "\n"


def native(provider):
    """Read provider-specific native MCP entries without modifying unrelated settings."""
    raw = read(cfg[provider])
    if raw is None:
        return {}

    obj = tomllib.loads(raw.decode()) if provider == "codex" else json.loads(raw)
    return obj.get("mcp_servers" if provider == "codex" else "mcpServers", {})


def drift(state):
    """Compare deployed files, links, managed instructions and MCP entries to the saved record.

    Report ordinary divergence rather than claiming to attest a potentially malicious guest.
    """
    if state is None:
        return []

    issues = []
    manifest = state["manifest"]
    release = root / state["release"]
    actual = {}
    if release.is_dir():
        for path in release.rglob("*"):
            if path.is_symlink():
                actual[str(path.relative_to(release))] = "symlink"
            elif path.is_file():
                actual[str(path.relative_to(release))] = hashlib.sha256(
                    path.read_bytes()
                ).hexdigest()

    for path in sorted(set(actual) | set(manifest["files"])):
        if actual.get(path) != manifest["files"].get(path):
            issues.append("release file: " + path)

    for provider in providers:
        for name in manifest["skills"][provider]:
            path = link(provider, name)
            if not path.is_symlink() or os.readlink(path) != link_target(
                provider, name
            ):
                issues.append(f"{provider} skill link: {name}")

        _, match = instruction_block(provider)
        actual_block = match.group() if match else None
        if actual_block != state["blocks"][provider]:
            issues.append(f"{provider} managed instructions")

        if provider == "codex" and state.get("instruction_mode") == "override-v3":
            raw = read(override)
            actual_hash = hashlib.sha256(raw).hexdigest() if raw is not None else None
            if actual_hash != state["override_sha256"]:
                issues.append("codex managed AGENTS.override.md")

        entries = native(provider)
        for name, expected in state["mcp"][provider].items():
            if entries.get(name) != expected:
                issues.append(f"{provider} MCP: {name}")

    return issues


def preflight(manifest, data, old, force):
    # Never replace an override that this deployer does not already own,
    # including on a v2 -> v3 migration, even with --replace-managed.
    """Check unmanaged collisions and managed drift before modifying any configuration files.

    Force may accept ordinary managed drift but never grants ownership of an unmanaged
    Codex override or colliding skill/MCP entry.
    """
    plain(override)
    owns_override = old is not None and old.get("instruction_mode") == "override-v3"
    check(
        owns_override or not exists(override),
        f"Unmanaged {override}; review/move aside before deployment",
    )

    for provider in providers:
        previous_skills = set(old["manifest"]["skills"][provider]) if old else set()
        desired_skills = set(manifest["skills"][provider])
        for name in previous_skills | desired_skills:
            skill_path = link(provider, name)
            if exists(skill_path):
                check(
                    name in previous_skills
                    and skill_path.is_symlink()
                    and os.readlink(skill_path) == link_target(provider, name),
                    f"Skill collision or changed link: {skill_path}; move it aside manually",
                )

        _, managed_block = instruction_block(provider)
        check(
            old is not None or managed_block is None,
            f"Unowned managed instruction block: {instructions[provider]}",
        )
        old_mcp = old["mcp"][provider] if old else {}
        existing = native(provider)
        for name in set(manifest["servers"]) - set(old_mcp):
            check(
                name not in existing, f"Unmanaged {provider} MCP name collision: {name}"
            )

        if old_mcp:
            check(
                shutil.which(provider) is not None,
                f"{provider} unavailable; cannot maintain previously registered MCP",
            )

    issues = drift(old)
    if issues and not force:
        raise ValueError(
            "Managed drift detected; run sbx-tools config review; use --replace-managed only after review: "
            + ", ".join(issues)
        )


def desired_server(server_spec):
    """Translate a portable MCP definition into native fields and expand the server directory token."""
    if server_spec["transport"] == "http":
        return {"type": "http", "url": server_spec["url"]}

    directory = str(current / "servers" / server_spec.get("source", ""))

    def subst(argument):
        """Replace the server-directory placeholder with its path in the current guest release."""
        return argument.replace("{server_dir}", directory)

    return {
        "type": "stdio",
        "command": subst(server_spec["command"]),
        "args": [subst(argument) for argument in server_spec.get("args", [])],
    }


def call_codex(args):
    # Do not run in an agent-controlled project. No shell, no secret output.
    """Invoke the native Codex MCP command outside the project; report failures without raw output."""
    result = subprocess.run(
        ["codex", "mcp", *args],
        cwd=home,
        capture_output=True,
        check=False,
    )
    check(
        result.returncode == 0,
        "Codex MCP command failed: " + args[0] + " (inspect guest CLI manually)",
    )


def register(provider, servers, previously, old_definitions):
    """Synchronize only managed MCP entries for one provider, returning the native entries actually present.

    Use Codex CLI for TOML mutations and structured JSON updates for Claude.
    When the provider is unavailable, defer new entries; preflight forbids losing old ones.
    """
    if not shutil.which(provider):
        logger.warning("%s CLI absent: MCP registration deferred", provider)
        return {}

    desired = {
        name: desired_server(server_spec) for name, server_spec in servers.items()
    }
    existing = native(provider)
    if provider == "claude":
        raw = read(cfg[provider])
        config_document = json.loads(raw) if raw is not None else {}
        if not previously and not desired:
            return {}

        entries = config_document.setdefault("mcpServers", {})
        for name in previously:
            entries.pop(name, None)

        entries.update(desired)
        atomic(cfg[provider], (json.dumps(config_document, indent=2) + "\n").encode())
    else:
        unchanged = {
            name
            for name in desired
            if name in previously
            and existing.get(name) == previously[name]
            and old_definitions.get(name) == servers[name]
        }
        for name in previously:
            if name in existing and name not in unchanged:
                call_codex(["remove", name])

        for name, spec in desired.items():
            if name in unchanged:
                continue

            args = ["add", name]
            args += (
                ["--url", spec["url"]]
                if spec["type"] == "http"
                else ["--", spec["command"], *spec["args"]]
            )
            call_codex(args)

    after = native(provider)
    check(set(desired) <= set(after), f"{provider}: expected MCP entries missing")
    return {name: after[name] for name in desired}


def deploy(manifest, data, old, force):
    """Apply a validated payload as a versioned guest release and update managed configuration.

    Snapshot prior files and links, atomically switch the current release pointer, then
    update skills, instructions and MCP. Save deployment metadata last. Attempt rollback
    on failure; this is not a cross-file atomic transaction.
    """
    preflight(manifest, data, old, force)
    old_manifest = (
        old["manifest"]
        if old
        else {"skills": {path: [] for path in providers}, "servers": {}}
    )
    managed = {
        link(path, name)
        for path in providers
        for name in old_manifest["skills"][path] + manifest["skills"][path]
    }

    link_backup = {
        path: os.readlink(path) if path.is_symlink() else None for path in managed
    }
    file_backup = {
        path: read(path)
        for path in [*instructions.values(), override, *cfg.values(), statefile]
    }

    old_pointer = os.readlink(current) if current.is_symlink() else None
    release_id = "releases/" + manifest["revision"][:12] + "-" + uuid.uuid4().hex[:10]
    release = root / release_id

    release.mkdir(parents=True)
    blocks = {}
    try:
        for dest, content in data.items():
            path = release / dest
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)

            # Source files are invoked explicitly by interpreter; no implicit chmod +x.

        temporary_pointer = root / (".current-" + uuid.uuid4().hex)
        temporary_pointer.symlink_to(release_id)
        os.replace(temporary_pointer, current)
        for provider in providers:
            previous_names = set(old_manifest["skills"][provider])
            desired_names = set(manifest["skills"][provider])
            for name in previous_names - desired_names:
                path = link(provider, name)
                if path.is_symlink():
                    path.unlink()

            for name in desired_names:
                path = link(provider, name)
                path.parent.mkdir(parents=True, exist_ok=True)
                if not path.is_symlink():
                    path.symlink_to(link_target(provider, name))

            raw, match = instruction_block(provider)
            content = data[f"instructions/{provider}.md"]
            if provider == "codex":
                # Remove exactly the old v2-managed block, never Docker guidance.
                if match:
                    updated = raw[: match.start()] + raw[match.end() :]
                    atomic(instructions[provider], updated.encode())

                # Global Codex override wins over the default AGENTS.md.
                check(content.strip(), "Empty Codex override not allowed")
                atomic(override, content)
                blocks[provider] = None
                continue

            block = make_block(content) if content.strip() else None
            if match:
                updated = raw[: match.start()] + (block or "") + raw[match.end() :]
            elif block:
                updated = raw + ("\n" if raw and not raw.endswith("\n") else "") + block
            else:
                updated = raw

            if updated != raw:
                atomic(instructions[provider], updated.encode())

            blocks[provider] = block

        tracked = {}
        for provider in providers:
            tracked[provider] = register(
                provider,
                manifest["servers"],
                old["mcp"][provider] if old else {},
                old_manifest["servers"],
            )

        state = {
            "manifest": manifest,
            "release": release_id,
            "blocks": blocks,
            "mcp": tracked,
            "instruction_mode": "override-v3",
            "override_sha256": hashlib.sha256(
                data["instructions/codex.md"]
            ).hexdigest(),
        }
        atomic(statefile, json.dumps(state, indent=2, sort_keys=True).encode())
    except BaseException:
        # Best effort rollback; no cross-file atomic filesystem transaction.
        for path, oldbytes in file_backup.items():
            atomic(path, oldbytes)

        for path, target in link_backup.items():
            if path.is_symlink():
                path.unlink()

            if target is not None:
                path.symlink_to(target)

        if current.is_symlink():
            current.unlink()

        if old_pointer is not None:
            current.symlink_to(old_pointer)

        shutil.rmtree(release, ignore_errors=True)
        raise

    # The new state is committed. Keep old releases for local inspection/recovery.
    logger.info("Configuration deployed. Start fresh agent sessions.")


def main():
    """Read payload and either compare deployment state or apply under the guest lifecycle lock.

    Apply refuses active T3/native agent processes and unsupported custom provider
    homes. Review does not alter native provider configuration.
    """
    mode, force = sys.argv[1:3]
    manifest, data = load_archive()
    root.mkdir(parents=True, exist_ok=True)
    for p in [root, root / "releases"]:
        check(not p.is_symlink(), f"Refusing symlink: {p}")

    if mode == "review":
        old = load_state()
        if old is None:
            logger.info("Not yet deployed; no existing managed state.")
        else:
            previous_manifest = old["manifest"]
            logger.info(
                "Deployed: %s | profile: %s",
                previous_manifest["revision"][:12],
                previous_manifest["profile"],
            )
            logger.info(
                "Instruction migration: %s -> override-v3",
                old.get("instruction_mode", "legacy-v2"),
            )
            changes = [
                p
                for p in sorted(
                    set(previous_manifest["files"]) | set(manifest["files"])
                )
                if previous_manifest["files"].get(p) != manifest["files"].get(p)
            ]
            logger.info(
                "%s", "Desired file changes: " + (", ".join(changes) or "(none)")
            )
            logger.info(
                "%s",
                "Desired MCP definitions changed: "
                + str(previous_manifest["servers"] != manifest["servers"]),
            )
            logger.info(
                "%s", "Guest drift: " + (", ".join(drift(old)) or "(none detected)")
            )
            for provider in providers:
                if shutil.which(provider) and set(old["mcp"][provider]) != set(
                    manifest["servers"]
                ):
                    logger.warning(
                        "%s: MCP registration differs from desired names", provider
                    )

        if exists(override) and (
            old is None or old.get("instruction_mode") != "override-v3"
        ):
            logger.warning(
                "Unmanaged AGENTS.override.md: deployment would refuse; review and move aside manually."
            )

        return

    check(mode == "apply", "Unknown operation")
    check(
        not os.environ.get("CODEX_HOME")
        or Path(os.environ["CODEX_HOME"]) == home / ".codex",
        "Custom CODEX_HOME unsupported",
    )
    check(
        not os.environ.get("CLAUDE_CONFIG_DIR")
        or Path(os.environ["CLAUDE_CONFIG_DIR"]) == home / ".claude",
        "Custom CLAUDE_CONFIG_DIR unsupported",
    )

    lifecycle = home / ".local/state/sbx-tools"
    lifecycle.mkdir(parents=True, exist_ok=True)
    with (lifecycle / "t3.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with socket.socket() as probe_socket:
            probe_socket.settimeout(1)
            check(
                probe_socket.connect_ex(("127.0.0.1", 3773)) != 0,
                "Stop T3 before changing config",
            )

        p = subprocess.run(
            ["pgrep", "-u", str(os.getuid()), "-x", "codex|claude|codex-linux.*"],
            stdout=subprocess.DEVNULL,
            check=False,
        )
        check(
            p.returncode == 1,
            "Native agent process active or pgrep failed; finish sessions first",
        )
        deploy(manifest, data, load_state(), force == "replace")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        main()
    # Convert guest deployment errors to a concise refusal at the CLI boundary.
    except Exception as exc:  # noqa: BLE001
        logger.error("Config deployment/refusal: %s", exc)
        sys.exit(1)
