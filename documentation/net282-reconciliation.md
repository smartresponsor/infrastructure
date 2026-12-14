# NET282 historical reconciliation

Scope: MCPEX #583, Wave A.2. Source baseline inspected:
Console MCP `d6e95aa99f06bcd7d62ce5a12c8c2fd6418610ba` (local cached origin/master).
This is a historical reconciliation, not an authorization to deploy.

| Historical NET282 material | Disposition |
| --- | --- |
| canonical-admission-gate, repo-facade-regression, real-mcp-e2e | Current Console projection and policy regression cover legacy 8, owner 37, review 39 and canonical grouped 71, including schema parity and denied/unconfirmed calls. Keep these product-owned tests; do not transplant old eight-only assumptions. |
| repo-socket-regression, repo-uds-e2e | Consolidated into Infrastructure qualification/repo-socket-regression.mjs. The experimental standalone listener uses 0600; it is distinct from the canonical grouped Unix tunnel regression (0660). |
| uds-adversarial and wrapper | Preserve historical finding: same-UID directory replacement/writer exclusion is not proven. Do not promote a post-bind inode check into an activation gate. |
| repo-mcp-e2e | Authentication remains a separate handler/runtime qualification; low-level socket test does not verify it. |
| rc-diagnostic, acceptance wrapper | Old full-suite failure is historical; do not replay or claim current full npm acceptance. |
| catalog-audit, existing-runtime-inspect, live-check, live-verify, resilience-audit | Historical operational probes; require current service/transport contract and sanitized outputs before reuse. |
| deploy-repo, fix-tunnel-profile | Historical mutation scripts; Deployment owner review only, never replay as qualification. |
| six NET282 markdown documents | Preserve dated design/provenance and open findings; not current runbooks. |

## Independent qualification

Run against an explicit trusted compiled module directory containing
repo-socket-security.js and repo-socket-listener.js. No live service, tunnel,
credentials, canonical checkout writes or production socket are used.
A short-lived synthetic Unix listener under /tmp is created and closed.
The fixture checks parent identity/mode, stale entries, symlinks, exclusive
routing and preservation of module bytes. Its result is not an authorization.

    node qualification/repo-socket-regression.mjs /absolute/compiled/engine

For a narrow exact-source qualification, export just the two TypeScript modules
from the explicit Console commit to a disposable directory and compile with the
available local TypeScript and Node types. Record commit, compiler version and
module hashes. This is not a full source build or hermetic dependency qualification.
Do not use a dirty checkout's dist as proof of commit provenance.
