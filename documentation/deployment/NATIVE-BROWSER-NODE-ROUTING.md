# Native Browser MCP rollout on graphical nodes

The canonical Browser MCP is a consumer of exact Console MCP Web operations.
On Control it projects the existing Web definitions to a specific enrolled
node. That node's Console runtime owns the canonical native checks, browser
worker, revisions, one-time approval receipts, and action evidence. No
second browser or raw CDP mutation API is introduced.

## Pinned ordinary hotfix
- Console MCP: `cb2574a05e99473eff3cf9aa3448d538b0787fb9` (PR #728).
- Browser MCP: `ffdeb2b644e4a3cfd64a3496c8b261cf8135ae77` (PR #67).
- Required archive SHA256: Console `e07767087fbde7eae7e559f67056d480d0b32952c80a3079213f27d8d3e7959e`, Browser `b530a6c2ad41e01a2b15d51c57acedc537432f1a4ce614102099cd23082a36c9`.
- Fresh generic installer: `install/native-browser-node.sh ARTIFACT_DIR NODE_EXECUTABLE WORKSPACE EXPECTED_NODE RETIRE_FIXTURE_0_OR_1`. The installer checks the root-owned enrolled site, uses the existing X11 session and profile, and requires explicit fixture retirement if one is configured. Artifacts are sealed and verified before install. It does not copy profile cookies or credentials.
- The corresponding explicitly scoped R730 deployment scripts in `install/site/r730/` are the exact scripts used for the rollout, with individual site acceptance before changing the Control registry.

## R730 site activation
Career was validated through the real ChatGPT connector with native bind,
capture, revision-bound approved fill, Preview and subsequent read.
The old Desktop-specific Loop fixture channel was only a qualification
mechanism. Retiring it during native Desktop adoption prevents duplicate
browser action planes. The fixture file and journals are preserved;
Loop's ordinary scoped Console consumer remains unchanged. The activation
checks that no Loop fixture journal is incomplete, all enrolled nodes have
the expected mTLS identity and native Console projection, and the seven
existing readiness endpoints remain healthy. The root-only backups retain
the prior config and node agent. No Edge process is restarted.

Live site-specific results and any exceptions belong in the corresponding
Vikunja migration task. The generic installer uses an explicit node ID and
retirement flag instead of a machine-name allowlist. It targets the existing
Linux native graphical profile, with the canonical 9224/8793 local worker
contract; Windows and additional desktop environments are separate profiles.

## Default-screen portability hotfix
Desktop's local XFCE terminal used `:0.0` in the same session as `:0`. Console #729 (`4cf420cc391872008b399d042d29a610377ac999`) normalizes only equivalent local default-screen notation, with 17/17 regressions and the live Desktop read-only session probe passing. The portable fresh installer now pins this Console archive (`730db39aeadd66f3bb66a0b9ffe0d43288f1950ced9838a3bb2a6ac3b22d2d50`). The original R730 site script remains pinned to #728 for the completed Outreach/Fundraising installations; the exact Desktop retry script is separately pinned to #729. Browser contract and worker bytes are unchanged.
