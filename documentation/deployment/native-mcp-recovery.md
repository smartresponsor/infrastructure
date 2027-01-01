# Native MCP startup and recovery

Run Console, Browser and Loop as separate site-configured services. Keep tunnels dependent on their own runtime service. With a Type=simple runtime, After alone does not guarantee that its HTTP listener is bound.

Install `provision/wait-mcp-loopback.sh` as a root-owned executable at `/usr/local/libexec/mcp-wait-loopback`. For each tunnel, a systemd drop-in may use:

```ini
[Service]
ExecStartPre=/usr/local/libexec/mcp-wait-loopback 18773
```

Use the actual *local runtime* port from that site's configuration, not the tunnel port. The bounded readiness probe accepts the unauthenticated HTTP GET 404/405 only from loopback; it adds no credential, authorization or catalog bypass. The tunnel must still pass its own authenticated MCP startup discovery. Enable the runtime and its tunnel's existing native boot dependency only after the site is configured.

Graphical browser nodes are separate from headless Control: install the node runtime and per-node root-owned site profile as documented in Console's `ops/browser-node/README.md`. Start its two user services at a real graphical login using an XDG autostart entry:

```ini
[Desktop Entry]
Type=Application
Name=Console Browser Node
Exec=/usr/bin/systemctl --user start console-browser-node-edge.service console-browser-node-agent.service
Terminal=false
```

Do not enable auto-login or expose CDP to other nodes. Keep node credentials scoped to the registered node. This example assumes the documented user-service names and an existing graphical session. For recovery, restart the node agent without restarting the browser if the application tab must remain pinned. Verify authenticated status/readiness, the exact node identity, and existing completed Loop receipt; never replay a completed cycle to recover it.

Reference site: R730 Control hosts Console, Browser and Loop; Desktop hosts the graphical browser node. Node names, paths, ports, user IDs, credentials and tunnel IDs are site configuration, not product constants.
