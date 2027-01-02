# Portable Watchdog profile (MCPP-41)

Source: smartresponsor/watchdog master 64e32bf65fc04f1281020bda28427bc7531b632f, PRs #4 and #5.
The Watchdog is an independent unprivileged systemd timer and observer;
a dedicated locally allocated non-login mcp-watchdog user has no supplemental groups;
the operator-owned site manifest supplies unit names and local readiness
ports. Install with the pinned source files and an explicit local site
inventory using `bash install/site-watchdog.sh SOURCE_DIR SITE_JSON`
as root. The installer never restarts existing services and refuses to
overwrite an existing watchdog or intentionally enabled broker.

Example site shape (not a machine-specific configuration):
```json
{"version":1,"services":[{"unit":"console-mcp.service"},{"unit":"console-control-tunnel.service","ready_port":18770}]}
```
The example port is illustrative; the actual deployment chooses it.
The default broker mode is disabled. A canonical broker that is installed
and explicitly enabled uses its native Restart=on-failure policy and
remains independent of the watchdog timer. The observer reports deliberate
disablement, fault, and mode drift distinctly. When the canonical broker
has not been provisioned, the operator command refuses activation instead
of creating an artificial service. Provision and qualify the real
Deployment broker separately only for an explicitly requested RC.

Routine fixes use targeted checks, normal Git/PR/merge and authorized
scoped installation with smoke/rollback, without release broker or full
RC scheduling. Broker mode changes do not turn a normal fix into a release.
See Watchdog docs/site-watchdog.md for operator commands.
