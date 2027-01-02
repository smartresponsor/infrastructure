# Native graphical site: existing Console MCP and Browser worker

This profile installs the existing canonical Console MCP native runtime,
Playwright Worker, and its existing desktop-session verifier on a fresh
graphical node with a pre-provisioned Edge profile. No new browser engine,
worker implementation, public MCP connector, or Release Broker is added.
The already running Edge and local mTLS read adapter stay alive during
this stage. A subsequent explicit routing change exposes the full canonical
Web operations from Control, not a duplicate action implementation.

The root-owned node manifest supplies the site owner and real profile. UID,
GID, paths, node binary, workspace and separate credentials are resolved
locally. The canonical legacy sealed-pair path is retained for compatibility
with the existing worker wrapper; the repository identity is browser-mcp.
No browser profile or credentials are copied. The local Console listener
is loopback-only bearer mode, the worker is loopback-only 8793, and the
desktop verifier uses the existing authenticated Unix IPC protocol.
The installer only obtains the ACL OS dependency when missing.

The selected source commits are Console 01e9b39386b43b2b33adb6bb56a30f4a96ed40ec
and Browser MCP 6fa86e5d9ade157b277b034f9507bbfe5cc0e283, with exact pinned
source/dependency archives and targeted tests. This is an ordinary scoped
native installation, not a release-candidate qualification. The installer
checks all 17 canonical Web tool registrations and the local target
inventory; it does not fill or submit forms. Existing Edge PID must not
change. Rollback removes only the fresh native pair, not the active
browser profile or original mTLS adapter. Site-specific remote action
admission and end-to-end external control acceptance remain the next step.

The selected Console includes the LightDM/XFCE portability fix (Console #727):
closing X11 sessions are excluded, live ambiguity is denied, and the expected
Xauthority is determined by the verified login service and account. The
native Career login probe and all 16 session regressions passed.
