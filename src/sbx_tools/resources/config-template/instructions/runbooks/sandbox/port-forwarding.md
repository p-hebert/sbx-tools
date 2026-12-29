# Serving applications and forwarding ports

The VM has its own localhost; it is not the Mac's localhost. For a development
server, bind to 127.0.0.1 in the VM where feasible. Report the chosen guest
port to the user.

The existing T3 lifecycle binds guest port 3773 to loopback and the host uses
sbx-t3-start NAME HOST_PORT. For another VM-local HTTP development service,
the user can choose an unused Mac loopback port and establish an SSH tunnel:
ssh -a -N -T -o ExitOnForwardFailure=yes -L 127.0.0.1:HOST_PORT:127.0.0.1:GUEST_PORT NAME.sbx

Replace placeholders with verified values. Do not enable agent forwarding.
Do not bind to 0.0.0.0 or publish to the network without user approval.
Docker's native port-publish mechanism may require binding to the guest
network interface; prefer the SSH loopback approach when supported.

Host-side services (including host.docker.internal) are not automatically
authorized. Do not reach out to Mac-local services, admin UIs or APIs without
explicit permission and narrow network policy. Keep pairing tokens private.
