# Premerge successor admission — design, not authorization

Status: source design and nonexecuting input/inventory validator for
MCPEX M9. No installed implementation, policy migration, lease issuance,
privileged execution or deployment is approved by this document.

## Existing boundary

The signed Console bundle and the three independently pinned installed
premerge operators form policy v3. The capsule v1, policy v3, source
snapshot and receipt remain interpreted exactly as before. In particular
the three signed operator copies must match installed hashes; additional
non-dist artifact members are denied. The fixed historical provisioner
pin used by Deployment prepare/pair seal is not an alias for new code.
Existing receipts remain evidence only; do not replay or rewrite them.

The administrative sealer has a separate merged-source contract. Its
canonical-source-manifest.json is not a premerge receipt or admission.
Premerge must still support a candidate commit not yet merged.

## Proposed versioned successor

Introduce a distinct capsule/policy/receipt version in the existing
Infrastructure premerge mechanism, not a new service or competing owner.
Define and review exact schemas and independent approving signer roles
before implementing any privileged consumer.

Bind the following in an independently approved, immutable admission
record (not candidate-controlled metadata):

- Exact Console candidate commit, tree, bundle digest and signer;
  exact reviewed Infrastructure and Deployment commits, trees, bundle
  digests and authorized signer identities. Verify the external commits
  against independently approved source baselines, not a moving ref.
- Installed provisioner, admission and launcher identities and protected
  assembler identity, including exact bytes and SHA-256. Installed operator
  trust comes from the independent approval, never candidate execution.
- A complete, fixed destination mapping for the 39 operators, eight
  additional sources and two separately classified scanner runtime assets. Each member binds owner repository, commit, source
  path, Git blob ID, file mode and SHA-256. No implicit paths or fallback.
- Exact original signed source inventory, lockfile, offline cache,
  toolchain identities, bounded build contract and output inventory.
- Existing run identity, expiry, exclusive lock and continuity evidence;
  final cleanup, artifact digest and evidence receipt. Receipt explicitly
  denies activation authority.

## Producer and verifier

1. Independently authorize the exact input record. Reject missing or extra
   fields, duplicate keys, wrong schema, expired or reused authorization.
2. Import bundles through the existing isolated source parser boundary,
   validate signatures and exact object identities, and preserve original
   snapshots. Never run candidate scripts or Git configuration as root.
3. Resolve only the approved canonical mapping from verified snapshots.
   Retained Console copies must match exactly; missing copies are supplied
   solely by approved external blobs. Reject unapproved additions, name
   collisions, links, mode drift and byte drift before building.
4. Form an explicitly distinguished derived snapshot and provenance
   inventory. Preserve original snapshot hashes independently. The
   complete derived source set is exactly signed Console source plus
   permitted missing mapped files and the versioned provenance member.
   Do not substitute it into the historical v3 snapshot verifier.
5. Run the existing bounded offline bwrap build, importing only admitted
   output after process exit. Verify exact derived source and output
   inventory, protected custody, toolchain/cache stability and input
   record continuity after build and after proof.
6. Produce the versioned receipt only after mandatory cleanup and unchanged
   production witness. Keep existing separate activation admission, release
   locks, rollback and historical evidence validation.

## Qualification before implementation and cutover

Review all producer/consumer schema dispatch in admission, provision,
broker, prepare, pair seal, activation verifier and historical retirement.
Preserve strict v3 behavior and hard pins for historical records. Use
separate version dispatch with no fallback to weaker schemas or inferred
approval. Native acceptance must independently demonstrate signature and
custody checks, snapshot closure, offline isolation, lock exclusion,
no replay, crash cleanup, incumbent continuity, rollback and receipt
rejection across versions. Exercise adversarial missing/drifted sources,
unexpected files, duplicate identities, wrong signer, stale pins, writable
parents, symlinks and changed output. No broker enablement or release
activation follows from this design.

Until reviewed implementation and native qualification, retain the
three Console premerge operator copies and any other signed-artifact
consumers not proven independent. Continue unrelated source deduplication.


## Implemented input consistency boundary (v4)

`admission/premerge-successor-contract.py` defines a strict input schema
and a pure inventory calculation. It is not imported by the installed
v1-v3 dispatcher and does not read/write files, run Git, launch a process,
issue a receipt or grant execution authority.

The raw input JSON must have schemaVersion 4, kind
premerge-successor-input, runId (32 lowercase hex), integer expiresAt
(within the next 24 hours), sources, operators, members, lockfileSha256,
cacheManifestSha256, toolchainSha256, buildContractSha256 and
activationEligible=false. The independent expected run identity and
approved SHA-256 of the raw input bytes are mandatory arguments.
Duplicate keys, extra/missing fields, nonfinite numbers and type drift
are denied. An input cannot approve itself.

The separate observed argument is a future protected verifier's output,
not another candidate-provided record. Each of the three source identities
binds commit, tree, signed bundle digest, signer fingerprint and a
canonical source inventory digest. Each inventory maps regular relative
file paths to Git blob ID, mode and SHA-256. Observations must match the
exact approved identities, four operator pins and complete 39+8+2
mapping. Obtain the 39 operators and eight additional source mappings
from the reviewed canonical assembler, not from the candidate. The two
scanner runtime asset destinations are fixed independently, outside the
flat install set. Installed premerge and assembler pins must match the
corresponding external inventory entries.

The calculation preserves the original Console inventory digest and
every original file; mapped retained members must match byte hash,
Git blob and mode, and missing members must match the approved external
inventory. Reject file/directory collisions and preexisting provenance,
release manifest or dist output. The result adds a deterministic
provenance member and a separate derived inventory digest. All outputs
explicitly deny execution, activation and receipt issuance.

Remaining implementation gates: protected independent approval issuer
and signer verification; exact source parser and complete inventory
observations, including authoritative mapping selection and scanner
policy pin compatibility; protected identity for this validator itself;
versioned lock/nonce consumption; controlled derived snapshot
materialization; existing offline build/cleanup and separate versioned
receipt verification at all consumers. The pure function accepts test
observations and cannot prove their custody, signatures, freshness or
one-time use on its own. No caller may treat a matching record and
self-computed observation as authorization.

Run `python3 -I -B qualification/premerge-successor-contract-regression.py`
for the nonexecuting contract fixtures and the existing
`qualification/premerge-source-boundary-regression.py` for v3 parity.
The exact Git fixture for this pass selected Console be8847f5,
Infrastructure 0ffe342e and Deployment 98d34b7e: 1145 original Console
members, 49 mapped members (48 retained, one supplied), 1147 derived
members including provenance. Bundle, signer, approval, installed custody,
cache and toolchain witnesses in that fixture were synthetic; actual
signed-bundle verification and native acceptance remain pending.

## Signed observation primitives

The separate nonroot premerge-successor-observations.py module reuses the
historical parser's protected digest and signed Git bundle verification.
It checks the exact commit, tree, signer, bundle digest, Git blob identity,
mode and inventory digest. Console uses the historical selected paths;
external repositories use complete tracked regular-file inventories.
Detached approval verification uses SSH namespace
console-mcp-premerge-successor-v4 and principal premerge-successor-approval,
with a separately supplied allowed-signers digest and raw approval digest.
These names are a proposed v4 contract, not installed trust configuration.

Run python3 -I -B qualification/premerge-successor-observations-regression.py.
Fixtures use real ephemeral SSH keys, signed commits, bundles and detached
approval signatures; only protected path custody is substituted in the
fixture. No production trust roots or approval are created. The module
does not establish namespaces, verify its own installation, enforce key
separation, consume nonces or authorize execution. Future protected caller
must bind distinct approval/source trust roots, exact code identities,
three source observations, authoritative assembler mapping and scanner
policy compatibility. Historical launcher and v3 dispatcher remain unchanged.

## Canonical observation composition (source qualification)

The nonroot premerge-successor-composition.py module combines three
previously verified source identities and inventories, independent installed
operator/build pins, and the existing strict input validator. It derives the
39+8 mapping via the canonical assembler, not the approval record, adding
the two separately bound Infrastructure runtime scanner assets. The assembler
must be an independently SHA256-pinned protected file; its exact loaded bytes
must agree with the approved operator observation and Deployment inventory.
Candidate assembler bytes are never imported. The existing historical
protected-file digest is required before and after loading. The two fixed
scanner check IDs must preserve exact command, arguments, selected workspace
mode, 10/30 minute limits and canonical asset SHA256 pins (fleet binds both).

Run python3 -I -B qualification/premerge-successor-composition-regression.py
for the eight source-composition regression cases. The exact local Git
qualification selected Console be8847f5 (1145 files), Infrastructure
5382df06 (124) and Deployment 6e2ce313 (93), producing 1147 derived
members, 48 retained and one supplied; repeated inventory digest equal.
The actual protected-file check denied the private fixture assembler;
only then was fixture custody substituted to exercise real assembler code
and Git objects. Source signer/bundle identities, approval, installed
operator and build witnesses in this exact-source run were synthetic.
The earlier real ephemeral signature fixtures are separate.

This source-only stage does not establish trusted caller/code identity,
independent approval/source key separation, imported-repository immutability
or actual signature-to-composition custody. No installed dispatch, nonce,
materialization, sandbox execution, receipt issuance or activation.
Keep the v3 dispatcher and transitional Console scanner copies unchanged
until independently qualified producer/consumer admission, including native
Windows packaging, is complete.
