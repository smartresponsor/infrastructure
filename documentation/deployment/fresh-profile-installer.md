# Fresh headless profile installer (MCPP-39 / #551)

This is the **fresh-host** deployment lane, not the protected production release
controller or Windows lifecycle tool. Existing deployment controllers, unit
drop-ins, installed configurations, occupied listeners, and any unqualified
optional profile are refused. Never use it to switch GOLD/SILVER or update a
running Console release. Native Windows/macOS remain separately qualified
platforms; no changes to their scripts or admission contracts.

## Explicit profile composition

| Profile | Source plan | Native install / activation |
|---|---|---|
| `console-core` | Core unit, public/nonsecret env and protected site v1 | Fresh local-only candidate; requires sealed artifact, explicit service identity and workspace, MCPP-40 runtime, VM qualification below |
| `browser-worker` | Requires Console + desktop site; independent Edge/Browsing units | Held: canonical desktop/browser-pair binding, profile custody and authenticated worker qualification |
| `watchdog` | Requires Console; independent timer/service | Held: reviewed deployment-controller authority and native observation/recovery qualification; never bypass its lock |
| `bootstrap-executor` | Independent transport, executor service and socket | Held: MCPP-38 (#550) native cross-UID credential/IPC qualification and canonical Bootstrap installer contract |
| `facade-ingress` | Requires Console; independent ingress definition | Held: independent authentication, least-privilege facade admission and positive OAuth proof |

No dependencies are implicitly selected. In the current slice, only exact
`["console-core"]` can proceed past the native gate. Unselected components
are `NOT_SELECTED`; selected but not yet natively admitted are `BLOCKED`.
This is deliberate, not a bypass or false claim that all five profiles work.
No browser, watchdog, Bootstrap, facade or tunnel unit is installed, enabled,
started, stopped or overwritten by headless core. The documented
`CONSOLE_MCP_EXTERNAL_WATCHDOG_HOST=disabled` controls only legacy in-process
workspace extensions; it is not a watchdog/deployment gate switch.

## 1. Read-only source qualification and packaging

Use an independent **clean** checkout on a new VM, not an existing installation.
Pin the reviewed Console commit (including MCPP-40) and Infrastructure commit.
Build from an unprivileged owner account:

```sh
cd "$CONSOLE_SOURCE_ROOT"
git rev-parse HEAD
git status --short
npm ci --ignore-scripts --no-audit --no-fund
npm run typecheck
npm run build
npm run test:ubuntu-diagnostics

# Place the candidate archive OUTSIDE the source checkout.
python3 -I -B "$INFRA_ROOT/provision/profile-artifact.py" pack \
  --source "$CONSOLE_SOURCE_ROOT" --source-sha "$REVIEWED_SHA" \
  --output "$CANDIDATE_ARCHIVE"
```

The packer checks the Git commit and every tracked blob/mode against its tree,
includes only tracked source and compiled `dist/` + locked-dependency
`node_modules/`, and emits a deterministic archive SHA256, manifest SHA256 and
build fingerprint; it does not include the owner's local untracked `.env`,
profiles, Git metadata, credentials, or `var/`. Keep the candidate private.
The artifact may contain the full reviewed public checkout/dependencies; it is
not a signed independent build receipt or production-release admission. The
administrator independently approves the exact archive and manifest hashes.

Copy `provision/profile-headless.example.json` to an owner-local manifest.
Replace every placeholder, including commit, manifest pin, absolute **resolved**
Node 22 executable (`readlink -f "$(command -v node)"`), and actual identity
IDs/names. For the existing OAuth/Codex profile, OAuth values must be the site's own
normalized origin/audience and issuer, not copied from another node.

For a **private single-owner headless Console**, use
`provision/profile-headless-private.example.json`. Replace `console.oauth`
with exactly `"privateTunnel": {"scope":"read"}`, or explicitly select
`"read-write"`. These modes are mutually exclusive: the private core listens
only on 127.0.0.1:3336, never on 3333/3334/3335. The public Cloudflare and
OAuth services are not required by this profile. Keep all listeners loopback. Plan
contains no token and performs no host mutation:

```sh
python3 -I -B "$INFRA_ROOT/provision/profile-installer.py" plan --manifest "$LOCAL_MANIFEST"
python3 -I -B "$INFRA_ROOT/provision/profile-installer.py" check --manifest "$LOCAL_MANIFEST"
```

`check` verifies the selected source commit, tracked files and Node 22. It is not
a native readiness claim. The manifest's `console.site` embeds the MCPP-40
runtime site v1 (protected `/etc/console-mcp/site.json`); the installer envelope
adds source/deployment artifact pins, Node path, service username/group and
either OAuth origins or the explicit private scope. No secrets in either JSON. Runtime identity is checked against
site.ownerUid, site.sharedGid, site.serviceUid and real Linux users/groups.
Source, immutable deployment, working repositories and state are distinct.
The first native slice requires canonical `/var/lib/console-mcp` as state root;
alternate state roots plan correctly but remain held while state-sensitive
runtime capabilities are qualified. The site read/write boundary cannot be
changed by MCP workspace edits.

## 2. Separate administrative preparation and immutable seal

Only from the local administrator's trusted shell on a fresh test VM, after
independent source and archive approval:

- Install the exact reviewed Infrastructure Python scripts
  (`provision/profile-installer.py`, `provision/profile-artifact.py`) and canonical
  `service/console-mcp.service` template under a **root-owned non-writable
  administrative tree**, preserving relative paths. Verify the installed file
  SHA256 values against the reviewed Git version; never execute a mutable
  workspace script as root. This document calls that tree `ADMIN_INFRA_ROOT`.
- Pre-provision a dedicated system account, primary group and non-privileged
  shared workspace group using locally chosen IDs. The service account has a
  nologin shell, home exactly `/var/lib/console-mcp`, no sudo/lxd/docker/etc.
  membership, and only its primary group plus the explicit shared workspace
  group. Example for an **unoccupied** site (substitute verified free names/IDs):
  `groupadd --system --gid <service-gid> <service-group>`;
  `useradd --system --uid <service-uid> --gid <service-group> --groups <shared-group> --home-dir /var/lib/console-mcp --no-create-home --shell /usr/sbin/nologin <service-user>`.
  Owner controls a single admitted workspace; on a fresh directory, create it
  with exact owner:shared-group and mode 2770 (ensure parent traversal is
  intentional). Do not recursively chown, apply blanket ACLs, grant sudo,
  use the owner as service user, or change existing worktree permissions. The
  installer preflights actual read/write/traverse using the selected service
  identity before writing any profile files.
- Retain state/deployment paths separately. The fresh profile never adopts an
  existing state directory, existing Console config, unit, drop-in, or occupied
  port. Existing live nodes use their existing authority. A fresh seal has
  no activation or migration authority.
- Transfer the approved archive to a root-only file with mode 0600 (e.g.
  root-owned `/root/console-candidate.tar`); compare its SHA256 to the explicitly
  approved pin. Store the manifest similarly in a protected root-owned location.
  Verify the checksum of the approved manifest and use the same bytes on each
  command. No secrets are printed or copied between sites.

```sh
sudo -n /usr/bin/python3 -I -B "$ADMIN_INFRA_ROOT/provision/profile-artifact.py" seal \
  --archive "$ROOT_ARCHIVE" --artifact-sha256 "$APPROVED_ARCHIVE_SHA256" \
  --manifest-sha256 "$APPROVED_MANIFEST_SHA256" --source-sha "$REVIEWED_SHA" \
  --destination "$DEPLOYMENT_ROOT"

sudo -n /usr/bin/python3 -I -B "$ADMIN_INFRA_ROOT/provision/profile-installer.py" install --manifest "$ROOT_MANIFEST"
```

The sealer accepts only a separately approved, bounded, root-protected archive.
It validates every member and link lexically, manually writes regular files
(no archive extraction helpers), verifies complete root-owned file/hash
inventory and Console build fingerprint, then publishes to an absent
destination under a protected `/opt` or `/srv` parent. Existing release
controller trees are refused. It creates three empty immutable mountpoints
(`var/run`, `var/log`, `var/transcript`). The fresh installer separately
revalidates all sealed bytes and root-only custody, including MCPP-40's
`dist/Policy/LinuxSiteConfig.js`. The core service uses a fixed least-privilege
unit template (NoNewPrivileges, ProtectSystem, empty capabilities, restricted
namespaces) with explicit identity, Node path and roots. A fresh random bearer
is generated locally into root:root 0600
`/etc/console-mcp/credentials.env`, distinct from site settings. The service
receives its own environment; this does not establish arbitrary-command
isolation inside Console and does not relax Bootstrap's separate isolation gate.

`install` writes only the core unit, environment, site, credential and
private receipt; creates narrowly owned fresh runtime state; daemon-reloads
without enabling/starting anything. Same manifest and exact installed bytes =
idempotent. The root-only journal records expected payload hashes before
publication; a partial transaction must be rolled back rather than overwritten.
State and immutable candidate are retained for inspection.

## 3. Explicit activation and profile-aware doctor

```sh
sudo -n /usr/bin/python3 -I -B "$ADMIN_INFRA_ROOT/provision/profile-installer.py" activate --manifest "$ROOT_MANIFEST"
sudo -n /usr/bin/python3 -I -B "$ADMIN_INFRA_ROOT/provision/profile-installer.py" doctor --manifest "$ROOT_MANIFEST"
# diagnostic/doctor.sh --manifest "$ROOT_MANIFEST" delegates to same doctor.
```

Activation starts only its own inactive core unit, then checks the exact
systemd-loaded unit without drop-ins and exact PID-reported loopback listeners
3333 (OAuth), 3334 (Codex bearer), 3335 (existing runner bearer). It checks all
three deny unauthenticated `/mcp`; verifies protected-resource metadata, then
performs actual authenticated MCP initialization, notification and tools/list
on 3334/3335. A failing gate stops only this new core; existing services and
other nodes are untouched. No public ingress or boot enablement is performed.
Positive OAuth access with a real operator-approved token, admitted tool
projection and host isolation require separate native acceptance (do not open
a tunnel merely after metadata/401/bearer PASS). This is a local candidate
readiness receipt, not permission to expose an endpoint.

```sh
sudo -n /usr/bin/python3 -I -B "$ADMIN_INFRA_ROOT/provision/profile-installer.py" rollback --manifest "$ROOT_MANIFEST"
```

Rollback verifies the exact receipt/pins and ownership of all staged files,
refuses external config/drop-ins or operator-added enablement, stops only a
core started by this installer, removes only its files and leaves runtime
state and immutable artifact in place. Interrupted rollback may be resumed
with the same manifest. Reusing retained runtime state on a future fresh
install requires a separately reviewed state migration; there is no automatic
state deletion or recursive takeover.

## Qualification status and remaining boundaries

Run from this Infrastructure checkout:

```sh
python3 -I -B qualification/profile-installer-regression.py
python3 -I -B qualification/profile-artifact-regression.py
bash -n provision/install-systemd.sh diagnostic/doctor.sh
CONSOLE_MCP_SOURCE_ROOT="$CONSOLE_SOURCE_ROOT" node qualification/ubuntu-worker-path-regression.mjs
node diagnostic/ubuntu-doctor-cdp-regression.mjs
```

Source-only fixtures cover two independent sites, alternate service IDs and
Node paths, exact manifest/role/paths refusal, legacy coupled installation
refusal, real systemd unit syntax, deterministic tracked-blob packaging,
no local env in archive, archive path/link escapes, mocked scoped
install/start/rollback and endpoint identity/authentication. No genuine root
seal, native VM install or OAuth login was performed by these source tests.
Complete the clean Linux VM qualification and #550/#552 integration before
admitting additional profiles. Existing GOLD/SILVER/Control were not changed.


## Private OpenAI Tunnel enrollment (after LOCAL_CORE_READY)

The private manifest generates an independent random root-only
`/etc/console-mcp/credentials.token` and passes it to Console using
systemd `LoadCredential=console-private-token:...`, not EnvironmentFile.
The existing OAuth and local Codex profile retains its original credential
file and listener contract. The installer doctor verifies 3336's exact process,
rejects missing/wrong tokens, initializes, lists the bounded ChatGPT catalog
and calls its read-only Console health tool. It does not assert tunnel or
ChatGPT readiness.

Connect only after local qualification. Provision a new OpenAI tunnel ID
and a scoped Tunnels Read + Use Platform API key. Use a separate tunnel-client
system service identity (no workspace rights) and a protected header file
derived locally from credentials.token, prefixed with "Bearer ". The header
and runtime key must be separate root-only inputs loaded into the tunnel
service through systemd credentials. Do not paste secrets into a command,
copy a GOLD/Bootstrap tunnel, or expose 3336 through public DNS. Use the
same approved OpenAI tunnel-client binary already qualified on this site.
For the authenticated local target use http://127.0.0.1:3336/mcp; inject the
local Authorization header for both MCP discovery and forwarding. Configure a
distinct loopback health port (e.g. 18770, after checking it is free).

Use [OpenAI Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)
for the current supported connection UI and flags. Enroll the new connector,
then verify the actual new site's health call through ChatGPT. Record local
and end-to-end evidence separately. This installer does not start or enable
the tunnel service, alter any active Console deployment or replace existing
public ingress. Native qualification is required before changing a live site.

### Optional internal Loop MCP consumer

A private read-write core may additionally select the internal atomic consumer
in its nonsecret manifest, e.g. `"privateTunnel": {"scope":"read-write","loopConsumerPort":3337}`.
The selected site port must be unused and not a reserved legacy/primary port.
The installer renders the second local listener and independent protected
`credentials.loop-token` using systemd LoadCredential. No public ingress is
provisioned. Doctor checks cross-token denial, exactly eight atomic/status
tools, and authenticated health from the same Console PID, in addition to the
unchanged external private path.

For an already installed private read-write core, the narrowly scoped
`profile-hotfix-private-loop.py` is a direct owner maintenance path (not a
release broker). It permits only a version/pin change plus explicit addition
of this one consumer, preserving site, service account, workspace, external
token and boot links. Stage an independently sealed approved candidate at an
absent `.console-loop-candidate-*` sibling of the existing deployment.
Supply protected old and new manifests, the staged root, the existing private
Console tunnel unit and its loopback health port. Example:

```sh
sudo -n /usr/bin/python3 -I -B /approved/admin/provision/profile-hotfix-private-loop.py \
  --old /root/current-manifest.json --new /root/loop-manifest.json \
  --stage /opt/.console-loop-candidate-example \
  --tunnel-unit console-site-tunnel.service --tunnel-health-port 18770
```

The tool checks current journal/release and authenticated idle health,
validates the candidate seal and existing tunnel dependency, retains the
old artifact/config/journal in a protected backup, stops only the selected
Console core (and its dependent tunnel), switches the exact candidate,
performs authenticated local and tunnel readiness checks and restores the
prior pinned files/runtime on failure. The prior external credential and
enablement are preserved. The backup phase marker remains available for
operator recovery after an interrupted process; the script never deletes old
runtime state or attempts a second owner. This is scoped to the specific
private Loop consumer addition, not a general production update or permission
to bypass release checks. A native short restart is required; other services
are not started or stopped. The Loop MCP consumer must receive its separately
protected local credential through owner-controlled provisioning, not an API key
or an existing ChatGPT bearer.
