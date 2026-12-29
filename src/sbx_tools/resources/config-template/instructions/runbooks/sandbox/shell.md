# Shell initialization and PATH

If a command is missing after installation, inspect command -v and PATH. Try a
fresh login shell, e.g. bash -l -c 'command -v java && java -version'. A shell
snapshot may have stale PATH.

Do not source bash_completion, SDKMAN completions or any tab-completion code
from /etc/sandbox-persistent.sh. Noninteractive shells lack COMP_WORDS,
COMP_CWORD and COMPREPLY, and completion scripts can break every command.

If shells stop emitting output after an environment change, inspect the persistent
file for the offending line, remove only the identified bad addition using a safe
guest shell, restart the session and verify with printf and command -v. If a
normal shell cannot start, ask the user to recover the guest via sbx exec rather
than making blind edits. Source only core NVM/SDKMAN initialization if needed.
