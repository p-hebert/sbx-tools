# .NET Aspire: IPv6 loopback through the proxy

Only consult this for .NET Aspire / DCP services. Some tooling accesses
http://[::1]:PORT and matches the bracketed spelling in NO_PROXY literally.
If a VM-local loopback request is incorrectly proxied (e.g. a 502), confirm
the listener and relevant client behavior first.

Prefer an application-scoped, temporary NO_PROXY setting for the affected
process, including the precise loopback form if the client supports it.
Do not apply a global proxy bypass or persist [::1] in NO_PROXY blindly:
some clients treat entries as regex character classes, which can match
unrelated hosts. If compatibility is uncertain, report the issue; do not
disable proxy enforcement or credential mediation.
