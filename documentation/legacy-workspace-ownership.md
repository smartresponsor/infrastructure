# Retired ENG-16 workspace ACL transaction

M9 (MCPEX #583, #578) eliminates the historical ENG-16 two-principal
ACL provisioning scheme. Native engineering operations run as alex
(UID 1000); runtime services have separate release and state access.
Do not grant console-mcp shared write access to engineering repositories.

The complete retired implementation (workspace-ownership.sh,
ownership-preflight.py, ownership-transaction.py) and all four original
qualification files remain at the exact
[Infrastructure pre-retirement commit 958c8976](https://github.com/smartresponsor/infrastructure/tree/958c897686935238d01b6e9c75218a4b550bd916).
Before source retirement, the archived suite passed shell syntax, static
entrypoint/negative checks, 6 preflight, 1 real ACL and 14 multi-target
transaction fixtures as the non-root engineering user. No current
tracked callers outside that suite were found across the surveyed
component repositories. Historical extraction inventory TSVs are
provenance, not active installation manifests.

This is source retirement only: do not execute historical apply or
recover, rewrite receipts, or delete rollback snapshots. The old
transaction targeted workspaces and Console generated dist; its durable
journal path was /var/lib/console-mcp-ownership/transaction.json. That
directory was not visible in the Bootstrap namespace at retirement;
this is not proof of host-level absence or journal reconciliation.
Any surviving historical state needs separately authorized read-only
review and an explicit disposition before removal. Preserve exact
archived source, inode/metadata evidence and rollback records.

Current engineering Git ownership protections, genuine transaction
exclusion, deployment rollback, Watchdog, and runtime-state/desktop
access permissions are not retired by this change. No host ACL
modification is performed by this source change.
