# Premerge successor admission — design, not authorization

Status: proposed source contract for MCPEX M9. No installed implementation,
policy migration, lease issuance, privileged execution or deployment is
approved by this document.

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
- A complete, fixed destination mapping for the 39 operators and eight
  additional sources. Each member binds owner repository, commit, source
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
