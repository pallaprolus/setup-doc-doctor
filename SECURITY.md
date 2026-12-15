# Security

Run only guides and repositories you trust. `--execute` runs arbitrary Bash
with your user's privileges. A temporary workspace and HOME are not a sandbox:
commands can access the host filesystem and network. Dependencies installed by
commands are also trusted code.

Use disposable CI VMs for onboarding checks. Do not provide repository secrets,
write tokens, cloud credentials, or production access. Keep workflow permissions
read-only and checkout credential persistence disabled. Never run untrusted pull
request commands with `pull_request_target`.

The tool uses a minimal environment and bounds captured logs. Output is not
automatically scrubbed for secrets; inspect reports before sharing them.
Timeout cleanup covers the Bash process group, not deliberately detached or
daemonized processes. Do not treat this tool as a hostile-code executor.

Report a vulnerability privately through GitHub's security reporting feature if
enabled, or contact the maintainer through their GitHub profile. Do not post
credentials or exploitable private infrastructure details in a public issue.
