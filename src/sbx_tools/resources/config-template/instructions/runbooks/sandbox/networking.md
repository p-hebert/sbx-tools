# Network access and policy

The proxy may deny HTTP(S) with 403 and a structured response body. Read the
body; distinguish a genuine policy block from a remote application's 403.
Identify the sandbox using SANDBOX_NAME (older kits: SANDBOX_VM_ID);
do not infer it from a path or Git branch.

If an approval is pending, report the exact sandbox and host. The user can
inspect the pending approval from their Mac:
- sbx policy approval ls
- sbx policy approval inspect APPROVAL_ID

For a local deny, an organization deny, or the default-deny policy, report
the reason and relevant destination. Never suggest removing a deny, changing
organization policy or allowing all domains. If access is essential, explain
the smallest required domain and why. The user may independently authorize
an exact sandbox-scoped allowance.

User-side diagnostics (replace NAME and HOST with verified values):
- sbx policy check network --sandbox NAME HOST
- sbx policy ls NAME
- sbx policy log NAME

Do not assume all versions have the same flags; ask the user to check --help
if a command differs. A network authorization does not authorize credentials.
