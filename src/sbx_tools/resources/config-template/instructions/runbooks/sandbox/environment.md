# Environment persistence

Docker's Debian guest normally sources /etc/sandbox-persistent.sh through BASH_ENV,
the login profile and interactive startup files. Check the actual environment
before assuming this path exists. A normal VM stop/restart retains installed
packages and files; deleting the VM does not.

For a needed persistent, non-secret environment setting, append only a reviewed,
idempotent export or initialization statement to that file after checking its
existing contents and ownership. Never place secrets or shell completions there.
Do not copy host environment variables, auth caches or shell profiles wholesale.

Keep project setup reproducible in a reviewed repository script rather than relying
solely on incidental guest state. Do not modify host configuration from the guest.
