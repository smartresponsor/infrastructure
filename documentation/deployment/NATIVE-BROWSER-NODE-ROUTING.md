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


## Automatic foreground recovery hotfix (#730)

The portable fresh installer now uses Console
`b73d54a47c50c2c36ef81b5ef152325def92d717`, tree
`cef8ac185caae9d8ebc18226a17b773f2a805324`, archive SHA256
`ddc34c6ab3fed0d035d684497b6d21e5882b94d109b8c69908596c23f60e439c`.
The Browser archive and its SHA256 remain unchanged. Existing graphical
nodes at the #728 or #729 baseline use
`install/site/r730/upgrade-native-foreground-pair.sh ARTIFACT_DIR`
(the exact applied script SHA256 is
`220c9dab76541707e864e741b0e975bcbc5c051e3ab93c40f4406284bdfa7838`).
The directory contains both archives. The upgrade retains both old
release directories and root-only configuration backups.

The worker path is paired with the Console release SHA even when Browser
bytes are unchanged. The installer materializes both immutable release
paths, changes only the exact existing Console and paired Browser path
references, and runs the canonical worker `--check-release` as its
service identity before starting it. A previously retained candidate is
accepted only if its contents and custody match the pinned archives.
The first Desktop attempt rolled back because the worker path still
referred to the old pair; the corrected script passed on all four nodes.
No Edge process was restarted. Native focus and read-only fixture capture
passed on Desktop, Outreach and Fundraising. Career runtime health passed;
its in-progress real application was left untouched.

The fresh installer remains node-parameterized. Historical per-site
install/activation scripts remain pinned to the releases actually used.
The ordinary hotfix operation does not require Release Broker or a new
browser profile.


## Viewport atomics and cookie worker parity

Fresh native installer pins Console 480a55d52d435bf943dd5a00fed67c2ca100477c
(#731; archive SHA256 6b67a1389eff54c90d20a576db00e9a2d3022bfb0e89779f0b126a39bdd72eda)
and Browser a890f866787f4d7147fd3591dc902d4c05890dad
(#69; archive SHA256 25e6dd0057ba3066496fa89ac3bfe4baabf170450ad55ef464c157b68ae9c6b3).
The exact native local contract now has 23 tools.

For already installed R730 #730 nodes, the historical
rollout-native-viewport.sh and its three associated site scripts reproduce
the verified coordinated #731/#68 rollout. They pin the intermediate Browser
archive, stop the node adapter and reject active leases, update the native
relay and worker together, verify the exact catalog before Control activation,
and restore the previously selected pair if a node or Control activation fails.
Do not use historical site scripts for a fresh installation.

After the #731/#68 baseline, upgrade-cookie-worker.sh reproduces the verified
Browser-only #69 update: preserve the Console runtime, Edge and browser profile,
validate the new paired directory and unchanged domain definitions, drain the
node adapter, restart only the local Browser worker and verify the exact child.
All four R730 worker upgrades and Console/Edge PID continuity were verified.
The Control consumer and Browser catalog are unchanged by cookie parity.
Fresh install syntax checked; no additional live installation or restart
was performed when recording this source update.

All five R730 scripts are immutable execution evidence, not a generic
deployment authority. Their exact bytes match the scripts staged and used
during site rollout. A subsequent release should generate new explicit
artifact pins and expected baseline rather than mutate these historical files.


## Shared CDP attach hotfix (#70)

The fresh installer now pins Browser `6399fa7c4ae26ddc2167b1acf3b0f3c18caef5ad`,
tree `5cb1fad68e0e033cd0b3f2f5e9f3ef84bab40ff5`, archive SHA256
`2988724baaf66581588dc86459f22071adf96e9dff430bd02fcd39ba80217245`.
Console #731 and the 23-tool native contract remain unchanged. The worker
uses Playwright `noDefaults` for existing Edge profiles and retains typed
attachment-stage evidence. 70/70 worker tests and isolated real Edge
13-tab reconnect (302 ms, browser preserved) passed on Ubuntu Gold.

For R730 nodes already on #69, the explicit prepared worker-only upgrade
is `install/site/r730/upgrade-attach-worker.sh ARTIFACT_DIR`, script SHA256
`9e7bf9f1ca9fd25d7d497f73142d014ba384295f37ebdef6bd98493506367bfb`.
It preserves Console, Edge profile and existing admission policy; run
between workflows. All four native nodes demonstrated successful exact
bind (`VISIBLE_TARGET_BOUND`, both readiness flags true) and successful
read-only DOM capture before the update. Read-only captures intentionally
return `BACKGROUND_TARGET_BOUND` even after exact foreground binding; this
is not a failed mutation or native-window proof. Live #70 rollout is
tracked separately, not implied by the pinned installer.
