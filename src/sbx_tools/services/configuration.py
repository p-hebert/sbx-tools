"""Compile committed agent configuration and deploy it through the sandbox boundary."""

import hashlib
import io
import json
import logging
import re
import subprocess
import tarfile
from pathlib import Path
from urllib.parse import urlsplit

from ..core.process import confirm, stream_stdout
from ..core.process import run as execute
from ..core.resources import GUEST, STARTER
from ..core.validation import (
    fail,
    is_safe_config_path,
    require,
    validate_config_name,
    validate_config_names,
)

logger = logging.getLogger(__name__)

GROUPS = ("common", "codex", "claude")
# Config is small, reviewed text/source, not a mechanism for shipping datasets.
# The input budget limits retained Git blobs; the payload has extra headroom
# because common resources are copied to both providers and a manifest is added.
# The guest independently enforces the same compiled-payload limit.
MAX_CONFIG_BYTES = 32 * 1024 * 1024
MAX_PAYLOAD_BYTES = 40 * 1024 * 1024


def run(args, **kw):
    """Execute a Git or sbx argument list using the common checked process wrapper."""
    return execute(*args, **kw)


def json_file(files, name):
    """Decode a required JSON document from the committed file mapping; fail if absent."""
    if name not in files:
        fail(f"Missing committed file: {name}")

    return json.loads(files[name])


def committed(root):
    """Read regular files from the config repository's committed HEAD into memory.

    Return the exact commit ID plus a relative-path-to-bytes mapping. Git archive
    excludes untracked files and uncommitted edits. Reject unsafe paths and symlinks;
    apply an input size budget before retaining bytes. Never copy the whole checkout.
    """
    revision = (
        run(
            ["git", "-C", str(root), "rev-parse", "--verify", "HEAD"],
            stdout=subprocess.PIPE,
        )
        .stdout.decode()
        .strip()
    )
    files = {}
    total_bytes = 0

    # Stream Git archive instead of first allocating the entire tar in memory.
    with (
        stream_stdout("git", "-C", root, "archive", "--format=tar", revision) as stream,
        tarfile.open(fileobj=stream, mode="r|") as archive_file,
    ):
        for item in archive_file:
            if item.isdir():
                continue

            if not item.isfile():
                fail(
                    f"Non-regular committed entry (symlinks not accepted): {item.name}"
                )

            if not is_safe_config_path(item.name):
                fail(
                    f"Potentially sensitive or unsupported committed entry: {item.name}"
                )

            total_bytes += item.size
            if total_bytes > MAX_CONFIG_BYTES:
                fail(
                    f"Committed configuration exceeds {MAX_CONFIG_BYTES // (1024 * 1024)} MiB "
                    f"at {item.name}; keep large files outside ai-config"
                )

            files[item.name] = archive_file.extractfile(item).read()

    return revision, files


def select_profile(files, requested, sandbox):
    """Choose explicit profile, sandbox-name profile, or default; validate its exact schema.

    The returned dictionary names skills, instruction fragments and MCP servers.
    No uncommitted profile or arbitrary filesystem path is accepted.
    """
    profile = requested or re.sub(r"^(codex|claude)-", "", sandbox)
    profile = validate_config_name(profile)
    if requested is None and f"profiles/{profile}.json" not in files:
        profile = "default"

    spec = json_file(files, f"profiles/{profile}.json")
    if not isinstance(spec, dict) or set(spec) != {"skills", "instructions", "mcp"}:
        fail("Profile fields must be skills, instructions, mcp")

    for group in ("skills", "instructions"):
        if not isinstance(spec[group], dict) or set(spec[group]) - set(GROUPS):
            fail(f"Invalid profile {group}")

    return profile, spec


def collect_runbooks(files, payload):
    """Add committed Markdown runbooks to the outgoing payload and return shared instructions.

    Every provider receives the shared sandbox instructions; linked runbooks stay
    separate to avoid loading all operational detail into model context.
    """
    base = "instructions/sandbox.md"
    if base not in files or not files[base].strip():
        fail(
            "Missing shared sandbox instructions in committed HEAD; run sbx-tools config upgrade, review and commit"
        )

    shared = files[base].decode("utf-8").strip()
    prefix = "instructions/runbooks/"
    runbooks = {
        path: content
        for path, content in files.items()
        if path.startswith(prefix) and path.endswith(".md")
    }
    if not runbooks:
        fail("No committed runbooks; run sbx-tools config upgrade and commit")

    for path, content in runbooks.items():
        content.decode("utf-8")  # Markdown is UTF-8
        payload["runbooks/" + path[len(prefix) :]] = content

    return base, shared


def collect_provider_config(
    files, profile_spec, payload, base_path, shared_instructions
):
    """Assemble each provider's selected skills and instruction fragments into the payload.

    Combine common and provider-specific skills; reject duplicate names. Shared
    sandbox guidance comes first, then the selected provider instruction fragments.
    Return the per-provider skill name lists for the manifest.
    """
    selected_skills = {}
    for provider in ("codex", "claude"):
        selected_skills[provider] = []
        for group in ("common", provider):
            for name in validate_config_names(profile_spec["skills"].get(group, [])):
                prefix = f"skills/{group}/{name}/"
                if prefix + "SKILL.md" not in files:
                    fail(f"Missing {prefix}SKILL.md")

                if name in selected_skills[provider]:
                    fail(f"Duplicate skill {name} for {provider}")

                selected_skills[provider].append(name)
                for source_path, data in files.items():
                    if source_path.startswith(prefix):
                        payload[
                            f"skills/{provider}/{name}/" + source_path[len(prefix) :]
                        ] = data

        sections = [shared_instructions]
        for group in ("common", provider):
            for name in validate_config_names(
                profile_spec["instructions"].get(group, [])
            ):
                source_path = f"instructions/{name}.md"
                if source_path == base_path:
                    continue

                if source_path not in files:
                    fail(f"Missing {source_path}")

                sections.append(files[source_path].decode("utf-8").strip())

        body = "\n\n".join(filter(None, sections))
        if "<!-- sbx-config:" in body:
            fail("Instruction source contains reserved marker")

        payload[f"instructions/{provider}.md"] = body.encode()

    return selected_skills


def collect_mcp_servers(files, profile_spec, payload):
    """Validate MCP registry entries selected by the profile and copy referenced source files.

    HTTP entries must use credential-free HTTPS; stdio entries use explicit command
    arguments and may reference a committed server directory. This prepares guest
    configuration only; it does not execute an MCP server or grant network access.
    """
    registry = json_file(files, "mcp/registry.json")
    if not isinstance(registry, dict) or not isinstance(registry.get("servers"), dict):
        fail("Invalid MCP registry")

    servers = {}
    for name in validate_config_names(profile_spec["mcp"]):
        server_spec = registry["servers"].get(name)
        if not isinstance(server_spec, dict):
            fail(f"Unknown MCP server: {name}")

        if server_spec.get("transport") == "http" and set(server_spec) == {
            "transport",
            "url",
        }:
            url = urlsplit(server_spec["url"])
            if (
                url.scheme != "https"
                or not url.hostname
                or url.username
                or url.password
                or url.query
                or url.fragment
            ):
                fail(
                    f"MCP {name}: require an HTTPS URL without credentials, query, or fragment"
                )
        elif server_spec.get("transport") == "stdio" and set(server_spec) <= {
            "transport",
            "command",
            "args",
            "source",
        }:
            if (
                not isinstance(server_spec.get("command"), str)
                or not server_spec["command"]
                or not isinstance(server_spec.get("args", []), list)
                or not all(
                    isinstance(argument, str)
                    for argument in server_spec.get("args", [])
                )
            ):
                fail(f"MCP {name}: invalid command/args")

            if "source" in server_spec:
                source = validate_config_name(server_spec["source"])
                prefix = f"mcp/servers/{source}/"
                entries = {
                    path: data
                    for path, data in files.items()
                    if path.startswith(prefix) and not path.endswith("/.gitkeep")
                }
                if not entries:
                    fail(f"MCP {name}: missing source directory {prefix}")

                for path, data in entries.items():
                    payload[f"servers/{source}/" + path[len(prefix) :]] = data
            elif any(
                "{server_dir}" in argument
                for argument in [server_spec["command"]] + server_spec.get("args", [])
            ):
                fail(f"MCP {name}: server_dir requires source")
        else:
            fail(
                f"MCP {name}: unsupported transport or fields (no secret fields accepted)"
            )

        servers["ai-config-" + name] = server_spec

    return servers


def build(root, requested, sandbox):
    """Compile one selected config profile into a manifest and gzip archive.

    Read committed HEAD, assemble provider files, then hash each payload member
    and record the source revision. Return (manifest, archive_bytes) for sync.
    The guest validates hashes before writing; this is integrity checking, not a signature.
    """
    revision, files = committed(root)
    profile, profile_spec = select_profile(files, requested, sandbox)

    payload = {}
    base, shared = collect_runbooks(files, payload)
    selected_skills = collect_provider_config(
        files, profile_spec, payload, base, shared
    )
    servers = collect_mcp_servers(files, profile_spec, payload)

    manifest = {
        "instruction_mode": "override-v3",
        "revision": revision,
        "profile": profile,
        "skills": selected_skills,
        "servers": servers,
        "files": {
            path: hashlib.sha256(data).hexdigest()
            for path, data in sorted(payload.items())
        },
    }

    payload["manifest.json"] = json.dumps(manifest, sort_keys=True, indent=2).encode()

    # Shared skills can expand the archive beyond the original repository size.
    # Fail on the host rather than transmitting a payload the guest will reject.
    if sum(map(len, payload.values())) > MAX_PAYLOAD_BYTES:
        fail(
            f"Compiled configuration exceeds {MAX_PAYLOAD_BYTES // (1024 * 1024)} MiB; "
            "reduce the selected resources"
        )

    archive_buffer = io.BytesIO()
    with tarfile.open(fileobj=archive_buffer, mode="w:gz") as archive_file:
        for path, data in sorted(payload.items()):
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o600
            archive_file.addfile(info, io.BytesIO(data))

    return manifest, archive_buffer.getvalue()


def sync(settings, sandbox, profile=None, review=False, force=False, yes=False):
    """Review or deploy a selected committed configuration into an existing sandbox.

    Build the payload entirely on the host, show the revision and selected resources,
    and stream the archive and packaged Python helper through sbx exec. Review mode
    reports drift; apply mode asks for confirmation and refuses unmanaged collisions.
    No writable mount of the host config repository is required.
    """
    validate_config_name(sandbox)
    manifest, data = build(
        settings.config_root, settings.profile(sandbox, profile), sandbox
    )
    logger.info(
        "Committed configuration: %s | profile: %s",
        manifest["revision"][:12],
        manifest["profile"],
    )
    for provider, skills in manifest["skills"].items():
        logger.info("%s: %s", provider, ", ".join(skills) or "(no skills)")

    logger.info("MCP: %s", ", ".join(manifest["servers"]) or "(none)")
    if not review:
        confirm("Deploy configuration? Finish agent sessions and stop T3 first.", yes)

    helper = (GUEST / "config-deploy.py").read_text()
    run(["sbx", "inspect", sandbox], stdout=subprocess.DEVNULL)
    run(
        [
            "sbx",
            "exec",
            "-i",
            sandbox,
            "python3",
            "-c",
            helper,
            "review" if review else "apply",
            "replace" if force else "safe",
        ],
        input=data,
    )


def template_files(source):
    """Validate the starter directory and list safe regular files for initialization."""
    require(
        source.is_dir() and not source.is_symlink(),
        f"Invalid template directory: {source}",
    )
    require(
        (source / "profiles/default.json").is_file()
        and (source / "instructions/sandbox.md").is_file(),
        "Starter pack lacks required profile or sandbox instructions",
    )
    files = []
    for path in sorted(source.rglob("*")):
        require(not path.is_symlink(), f"Starter pack symlink not allowed: {path}")
        relative_path = str(path.relative_to(source))
        require(
            is_safe_config_path(relative_path),
            f"Unsafe template entry: {relative_path}",
        )
        if path.is_file():
            files.append(path)
        else:
            require(path.is_dir(), f"Nonregular template entry: {path}")

    return files


def init(settings, destination=None, starter=None):
    """Create a new local config checkout from the bundled or supplied starter.

    Refuse an existing destination; initialize Git but never commit or publish.
    """
    destination_path = (
        Path(destination).expanduser() if destination else settings.config_root
    )
    source = Path(starter).expanduser().resolve() if starter else STARTER
    files = template_files(source)
    require(
        not destination_path.exists() and not destination_path.is_symlink(),
        f"Destination already exists: {destination_path}",
    )
    destination_path.mkdir(parents=True, mode=0o700)

    for source_file in files:
        target_file = destination_path / source_file.relative_to(source)
        target_file.parent.mkdir(parents=True, exist_ok=True)
        with target_file.open("xb") as target_stream:
            target_stream.write(source_file.read_bytes())

    run(["git", "-C", str(destination_path), "init", "-b", "main"])
    logger.info("Initialized %s; review and commit. Nothing pushed.", destination_path)


def upgrade(settings, destination=None, starter=None):
    """Add missing sandbox guidance and runbooks to an existing config checkout.

    Preflight every destination and refuse the entire operation on a divergent file
    or unsafe parent. Identical files are retained; the user reviews and commits.
    """
    root = (
        Path(destination).expanduser() if destination else settings.config_root
    ).resolve()
    source = Path(starter).expanduser().resolve() if starter else STARTER
    template_files(source)
    git_root = subprocess.check_output(
        ["git", "-C", str(root), "rev-parse", "--show-toplevel"], text=True
    ).strip()
    require(
        Path(git_root).resolve() == root and (root / "profiles/default.json").is_file(),
        "Expected existing ai-config checkout",
    )
    files = [
        source / "instructions/sandbox.md",
        *sorted((source / "instructions/runbooks").rglob("*.md")),
    ]
    require(
        len(files) > 1 and all(source_file.is_file() for source_file in files),
        "Missing sandbox runbooks",
    )

    additions = []
    collisions = []

    for source_file in files:
        target_file = root / source_file.relative_to(source)
        for parent in target_file.parents:
            if parent == root:
                break

            require(
                not parent.is_symlink() and (not parent.exists() or parent.is_dir()),
                f"Unsafe parent {parent}",
            )

        if target_file.is_symlink() or (
            target_file.exists()
            and (
                not target_file.is_file()
                or target_file.read_bytes() != source_file.read_bytes()
            )
        ):
            collisions.append(str(target_file))
        elif not target_file.exists():
            additions.append((source_file, target_file))

    require(
        not collisions,
        "Existing divergent files; no changes made: " + ", ".join(collisions),
    )
    for source_file, target_file in additions:
        target_file.parent.mkdir(parents=True, exist_ok=True)
        with target_file.open("xb") as target_stream:
            target_stream.write(source_file.read_bytes())

        logger.info("Added %s", target_file.relative_to(root))

    logger.info("Added %s files; review and commit.", len(additions))
