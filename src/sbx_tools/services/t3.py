"""Install guest T3 and its lifecycle helpers; expose a loopback SSH tunnel."""

import logging
import os
import re
import subprocess

from ..core.process import confirm, run
from ..core.resources import GUEST
from ..core.validation import require, validate_sandbox_name
from . import sbx

logger = logging.getLogger(__name__)

HELPERS = ("start-t3", "stop-t3", "snapshot-state")
INSTALL_HOSTS = (
    "t3.codes",
    "github.com",
    "api.github.com",
    "release-assets.githubusercontent.com",
)
# Both snippets run inside the guest, not in a host shell.
GUEST_SOCKET_CHECK = """
import socket
import sys

probe = socket.socket()
probe.settimeout(1)
sys.exit(1 if probe.connect_ex(("127.0.0.1", 3773)) == 0 else 0)
"""

WRITE_HELPER = """
set -e
umask 077
mkdir -p "$HOME/.local/bin"

destination="$HOME/.local/bin/$1"
temporary=$(mktemp "$HOME/.local/bin/.sbx-helper.XXXXXX")

cat > "$temporary"
chmod 700 "$temporary"
mv -f "$temporary" "$destination"
"""

DOWNLOAD_INSTALLER = """
umask 077
mkdir -p "$HOME/.local/state/sbx-tools"
curl -fsSL https://t3.codes/install.sh -o "$HOME/.local/state/sbx-tools/t3-install.sh"
"""


def install_t3(settings, name, yes=False, version=None):
    """Install or verify T3 in the guest and deploy packaged lifecycle helpers.

    Ensure no existing server listens. If T3 is absent, temporarily allow only
    required installer hosts, display the downloaded upstream script, and require
    explicit confirmation even with --yes. Remove only rules added by this call
    in finally. Existing binaries are retained; guest commands never execute on
    the host. No automatic credentials are provided.
    """
    validate_sandbox_name(name)
    sbx.start(name)
    sbx.invoke(
        "exec",
        name,
        "bash",
        "-c",
        "command -v flock >/dev/null && command -v python3 >/dev/null && command -v pgrep >/dev/null && command -v tar >/dev/null",
    )
    require(
        sbx.invoke(
            "exec", name, "python3", "-c", GUEST_SOCKET_CHECK, check=False
        ).returncode
        == 0,
        f"Stop existing T3 first; run sbx-tools t3 stop {name}",
    )

    status = sbx.invoke(
        "exec", name, "test", "-x", "/home/agent/.local/bin/t3", check=False
    ).returncode
    require(status in (0, 1), "Unable to check existing T3")

    if status:
        # --yes only waives routine confirmations; external installer still requires explicit review.
        confirm("Temporarily allow installer and release hosts in this sandbox?")
        added_hosts = []
        try:
            for host in INSTALL_HOSTS:
                result = sbx.invoke(
                    "policy",
                    "check",
                    "network",
                    "--sandbox",
                    name,
                    host,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    check=False,
                ).stdout
                if re.search(r"^\s*Allowed:", result, re.MULTILINE):
                    continue

                require(
                    re.search(r"^\s*Denied:", result, re.MULTILINE),
                    "Unrecognized policy check result",
                )
                sbx.invoke("policy", "allow", "network", "--sandbox", name, host)
                added_hosts.append(host)

            installer_path = "/home/agent/.local/state/sbx-tools/t3-install.sh"
            sbx.invoke(
                "exec",
                name,
                "bash",
                "-c",
                DOWNLOAD_INSTALLER,
            )
            sbx.invoke("exec", name, "cat", installer_path)
            confirm("Execute displayed upstream installer inside VM?")
            version = version or os.environ.get("SBX_T3_VERSION")
            sbx.invoke(
                "exec",
                *(["-e", f"T3CODE_VERSION={version}"] if version else []),
                name,
                "sh",
                installer_path,
            )
        finally:
            # Revoking temporary allowances is cleanup already authorized
            # by the installation workflow; do not prompt a second time.
            failures = []
            for host in added_hosts:
                if sbx.invoke(
                    "policy",
                    "rm",
                    "network",
                    "--sandbox",
                    name,
                    "--resource",
                    host,
                    "--force",
                    check=False,
                ).returncode:
                    failures.append(host)

            require(
                not failures,
                "Could not revoke temporary rules; inspect manually: "
                + ", ".join(failures),
            )

    sbx.invoke("exec", name, "/home/agent/.local/bin/t3", "--version")

    for helper in HELPERS:
        sbx.invoke(
            "exec",
            "-i",
            name,
            "bash",
            "-c",
            WRITE_HELPER,
            "bash",
            helper,
            input=(GUEST / helper).read_bytes(),
        )

    logger.info("T3 ready. Inspect network policy before use.")


def start_t3(name, port=3773):
    """Forward a host loopback port to guest loopback 3773 and run the guest helper.

    SSH remains in the foreground and agent forwarding is disabled. Closing the
    SSH session closes the tunnel; the managed server lifecycle is guest-side.
    """
    validate_sandbox_name(name)
    require(1024 <= port <= 65535, "Host port must be 1024–65535")
    sbx.start(name)
    require(
        sbx.invoke(
            "exec", name, "test", "-x", "/home/agent/.local/bin/start-t3", check=False
        ).returncode
        == 0,
        "Run sbx-tools t3 install first",
    )
    logger.info("Open http://127.0.0.1:%s", port)
    run(
        "/usr/bin/ssh",
        "-a",
        "-T",
        "-o",
        "BatchMode=yes",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-L",
        f"127.0.0.1:{port}:127.0.0.1:3773",
        f"{name}.sbx",
        "exec /home/agent/.local/bin/start-t3",
    )


def stop_t3(name, yes=False):
    """Stop the managed guest T3 server without snapshots or VM shutdown.

    Require an existing sandbox and installed guest stop helper. Ask the user
    to finish active turns unless routine confirmation is waived. Propagate
    helper failures, including an unmanaged server still occupying the port.
    Do not explicitly start the VM or alter its configuration.
    """
    validate_sandbox_name(name)
    sbx.existing(name)
    require(
        sbx.invoke(
            "exec", name, "test", "-x", "/home/agent/.local/bin/stop-t3", check=False
        ).returncode
        == 0,
        "Managed T3 stop helper unavailable; check sandbox state and installation",
    )

    confirm("Finish active agent turns; stop managed T3?", yes)
    sbx.invoke("exec", name, "/home/agent/.local/bin/stop-t3")
    logger.info("No conversation snapshot or VM shutdown requested.")
