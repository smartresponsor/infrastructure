# Desktop/system diagnostic reconciliation (Wave A.3)

MCPEX #583. Historical Console scripts: desktop-display-input-diagnostic,
edge-cpu-readonly, edge-gpu-proc-inspect, ubuntu-thermal-diagnostic-20261027.
Replace their reusable local-observation subset with
`diagnostic/desktop-system-diagnostics.py`. No new MCP tool or runtime service.

- CPU: exact browser comm, current UID, measured elapsed interval, PID/start
  identity, no cmdline, no hard-coded PID. This does not replace the Desktop
  Agent's session-authorized CPU IPC. No process role or GPU utilization claim.
- Thermal: bounded sysfs millidegree samples, including explicit unavailable
  counters. No raw kernel journal or full hardware inventory.
- Desktop: system-service states, session count, RDP listening counts. No
  user bus inference, window titles, input identifiers or interaction authority.
- Existing Desktop Agent IPC/selftest and passive protocol remain with their
  owner; do not copy or execute window activation or session startup scripts.
- Browser CDP target inventory, SystemInfo process/GPU replies belong to
  Browsing. Direct CDP endpoints in the historical scripts must not bypass M8
  transport and authorization. A separate offline projection can be tested
  without connecting to any browser; no live CDP probe in this package.

Run: python3 -I -B diagnostic/desktop-system-diagnostics.py --interval 2

Tests: python3 -I -B diagnostic/desktop-system-diagnostics-regression.py

An observation is not a health verdict. Partial/unavailable returns exit 2;
no_data is not zero usage or proof that a browser is stopped. Local samples
cannot establish production visibility, GPU acceleration or isolation.
Historical source files are retained pending custody review.
