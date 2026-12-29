# Connectivity troubleshooting

First distinguish 403 policy denials (read networking.md) from DNS, TLS,
connection refusal, timeouts and upstream service failures. Inspect exact
errors with a bounded request to the already-approved endpoint. Do not send
secrets in diagnostic output or disable TLS verification.

If repeated timeouts suggest an IPv4/IPv6 problem, report symptoms rather
than modifying the host. Docker's proxy can misdetect which IP families are
usable. The host owner may inspect non-loopback interfaces and consult the
Docker documentation for DOCKER_SANDBOXES_IP_STACK (ipv4only, ipv6only or
dual-stack). This is a host daemon setting; changing it may affect other
sandboxes. Do not ask for broad network exceptions as a workaround.
