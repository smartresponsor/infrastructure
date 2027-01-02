# Site service crash recovery

The site Watchdog remains an unprivileged observer. Native systemd owns
recovery, so there is no privileged autonomous Watchdog command channel
or full release qualification. Release Broker is not part of this graph.

The existing root-managed Watchdog service inventory is the allowlist.
Supply a separate site graph `{"version":1,"edges":[["parent.service","child.service"]]}`.
The installer verifies that each unit is enabled, active and a long-lived
service. Existing BindsTo/Requisite relationships are retained. Parent
Wants child, child After/PartOf parent, and newly linked children use
Requisite. Each daemon gains Restart=on-failure, RestartSec=5s and
bounded StartLimit (6 starts in 120s). A sustained crash loop is observed
as unhealthy, not repeatedly forced through systemd rate limiting.

Use the root-owned, pinned installer:
`python3 -I -B install/site-recovery.py site-recovery.json` for read-only plan;
`sudo python3 -I -B install/site-recovery.py site-recovery.json --apply` for activation.
Fresh-only drop-ins, native systemd verify, daemon-reload, live PID and
Watchdog health checks; rollback only written drop-ins on error. No live
MCP restart or Broker state changes are performed. Direct intentional
stop remains stopped; explicit parent start/restart restores its children.
Reboot behavior follows existing enabled units; live reboot is not required
or performed during the installation.

Native systemd user fixtures test both BindsTo and Requisite three-stage
graphs. Crash at every layer, deliberate stop, explicit start/restart,
and prerequisite non-start are checked without touching actual MCPs.
Source-level unit tests check graph constraints and rendering.
