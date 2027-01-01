# Protected Ubuntu release controller

This is the canonical source of the previously host-only `/opt/console-mcp-deploy`
controller. Deployment requires an independently authenticated root session. The
Console MCP service retains `NoNewPrivileges`; it cannot deploy itself or obtain
sudo credentials. Never run these operations through its service account.

The source checkout must be clean at a verified full `origin/master` SHA. Run as
alex, replacing `SHA` with that exact revision:

```sh
repo=/home/alex/smartresponse/mcp/console-mcp-global-validation-20261030
sha=SHA
sudo /usr/bin/python3 -I "$repo/ops/ubuntu/script/prepare-console-release.py" --source "$repo" --sha "$sha" --seal
sudo /usr/bin/python3 -I "/opt/console-mcp-deploy/releases/$sha/ops/ubuntu/deployment/prepare.py" prepare --sha "$sha"
sudo /usr/bin/python3 -I /opt/console-mcp-deploy/prepare.py validate --sha "$sha"
sudo /usr/bin/python3 -I /opt/console-mcp-deploy/deploy.py verify
sudo /usr/bin/python3 -I /opt/console-mcp-deploy/deploy.py apply
```

Sealing exports committed source, installs pinned dependencies and builds as
unprivileged alex. Root verifies and seals the complete inventory. Preparation
derives rollback from the *loaded* production bind mounts and authenticated build,
archives private unit/environment/controller state under `checkpoints/`, refreshes
exact browser/process identities and configures independent loopback probe units.
It never restarts production. Old registries and caller-supplied readiness flags
are not evidence. Unexpected drop-ins, missing native foreground, changing browser
identities and active queued operations fail closed.

Continuity pins page target IDs, browser instance/PID/start time, native windows
and authenticated worker service PIDs. Ephemeral iframe and JavaScript-worker
target IDs can change during normal page execution; they are inventory evidence,
not independent browser-session attachment identities. Replacing a page, browser
instance or authenticated worker still fails the gate.

Validation actually starts both protected rollback and candidate under production
hardening with independent run/log/transcript/workspace paths and synthetic bearer
credentials. It checks authenticated fingerprints, read-only permissions, platform
diagnostics, native visibility and an inert interaction lease. No click is issued.
The current service and browser identities must remain unchanged. Proof is fresh
for ten minutes; rerun validation when it expires.

Apply uses one POSIX lock, a durable pending journal, atomic systemd publication and
authenticated post-cutover gates. Failure restores the verified old release. After
an interrupted apply, run `sudo /usr/bin/python3 -I
/opt/console-mcp-deploy/deploy.py recover`; explicit rollback uses the same command
with `rollback`. Terminal recovery receipts never repeatedly restart the service.
Keep both sealed trees, their manifests and the private checkpoint until successful
live verification and the retention decision. Do not modify browser profiles,
cookies, production environment bytes or session data.

Run `python3 -I ops/ubuntu/deployment/regression.py` on Linux for transaction,
interruption, cross-process lock, seal, source identity, dynamic browser baseline
and authenticated transport contracts. The fixtures do not touch systemd or actual
production paths. Root mode additionally exercises root-owned seal verification;
unprivileged mode proves that unsealed artifacts are refused.


## M9: canonical systemd installer source qualification

The historical source-preview renderer is `provision/install-systemd.sh`.
For fresh headless Linux nodes see the [profile installer](fresh-profile-installer.md) (MCPP-39);
legacy no-argument coupled installation is retired. Its five unit
templates are sourced from this repository's `service/` directory, not
from Console. Explicitly select a reviewed Console source checkout for
environment examples via CONSOLE_MCP_SOURCE_ROOT. CONSOLE_MCP_ROOT
selects the intended deployment path; CONSOLE_MCP_WORKSPACE_ROOT selects
the workspace. From Infrastructure, use the following source-only checks
with the intended absolute paths exported:

    bash -n provision/install-systemd.sh
    bash provision/install-systemd.sh --print-env
    bash provision/install-systemd.sh --check
    node qualification/ubuntu-worker-path-regression.mjs

The regression uses scratch copies, tests that a missing canonical unit
cannot fall back to a stale Console template, and rejects missing source
selection. No privileged host commands or systemd state changes occur.
This is not native installation acceptance. The historical mutating branch has been retired.
The fresh-profile installer is a separate lane and must not replace the
existing protected release authority. The source fix does not authorize a new
installation or replace existing deployment admission. The Console-only
CI no longer tests an embedded installer; this separate Infrastructure
qualification is required for installer changes.


## M9: Grants installer qualification

Both existing Grants installers use canonical Infrastructure/service
units. The semantic installer requires explicit CONSOLE_MCP_SOURCE_ROOT
for --check/--install; --status does not depend on a source checkout.
Run python3 -I -B qualification/grants-installer-source-regression.py
for offline qualification. The administrative
qualification/grants-service-preflight.ps1 is a separate host preflight;
do not run install checks expecting a new service on an occupied port.
The semantic unit's legacy checkout binding is not a qualified sealed
release. Native installation remains held pending that review.
No source qualification authorizes a browser action or deployment.


## M9: final systemd source qualification

The canonical unit templates and persistent repository-worker unit
checks live under service/ and qualification/. Run the existing
ubuntu-worker-path-regression.mjs with an explicit reviewed
CONSOLE_MCP_SOURCE_ROOT; run node qualification/systemd-worker-unit-regression.mjs
for the repository-write unit contract. The older disabled worker's
transaction and rollback compatibility checks are in Deployment/regression.py.
The core/watchdog shared state-bind assertions moved to the canonical
renderer fixture; Console retains its actual runtime-maintenance tests.
This is source qualification only, not authorization to enable the
historical repository-write worker or modify any installed unit.

## M9: independent premerge producer boundary

Existing policy v3 admits one signed Console bundle and exact hashes of
the three installed premerge operators. Its source parser, import and
artifact verification deliberately require signed snapshot parity and
reject non-dist additions. The administrative canonical sealer is a
different producer; its externally supplied operator payload/provenance
must not be inserted into the legacy premerge artifact or treated as a
premerge acceptance receipt. Preserve the three required Console
operator copies and historical provisioner pins until a separately
reviewed successor admission contract binds every external source,
operator identity and output inventory. No schema-v3 reinterpretation,
receipt replay, privilege or sandbox changes. The Console administrative
sealer source itself is not required by that v3 gate.

Run python3 -I -B qualification/premerge-source-boundary-regression.py
for offline contract checks. Native premerge acceptance is not implied.
