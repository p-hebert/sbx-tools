# Installing development dependencies

The observed Docker Hardened Images guest uses Debian 13 / ARM64, Python 3.14,
git, uv and a private Docker daemon. Check /etc/os-release, uname -m and command -v;
do not assume versions or architectures across future templates.

Prefer existing tools, reviewed package sources, pinned versions, lockfiles,
and isolated project environments. For Debian packages use apt-cache search
and, if necessary, sudo apt-get update && sudo apt-get install -y PACKAGE
with PACKAGE replaced by the reviewed package name. Network policy may block
repository access; report the exact destination rather than bypassing it.

Some templates use Debian and Docker Hardened Images package repositories.
Check package availability before selecting a toolchain. Native builds may
need build-essential. Do not install external scripts on the Mac or use
unreviewed installers, broad network allowances, or private host credentials.
