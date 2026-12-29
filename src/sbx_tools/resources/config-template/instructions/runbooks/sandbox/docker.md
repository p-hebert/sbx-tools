# Docker inside the sandbox

Use the VM's own Docker daemon for builds, tests and temporary containers.
Never mount or request the Mac's Docker socket, host root filesystem, host
credentials or SSH agent. Treat pulled images and build steps as untrusted;
review Dockerfiles, pin dependencies where practical, and prefer least privilege.

Ports exposed by a child container are within the VM. Inspect Docker's
published ports and reachability from the VM; avoid broad proxy bypasses.
For Mac UI access see port-forwarding.md. Keep traffic loopback-local where
possible. Network policy also applies to required registries; report an exact
blocked registry if genuine access is needed. Avoid privileged containers or
wide host bind mounts unless specifically necessary and authorized.
