# Legacy ENG-16 workspace ACL recovery and qualification

This is historical migration/recovery code, not the target Single Owner
engineering model (MCPEX #583, M9). Do not provision new named-user ACLs
for routine Git or builds, and do not use this suite as a new owner gate.
The existing provision scripts are retained pending verified host retirement
and journal reconciliation. A privileged operator must independently verify
the source, exact targets, existing journal and authorization before any
historical recovery. Never run apply or recover automatically.

The legacy transaction targeted only workspaces and Console generated dist.
It excluded source repositories, .git, credentials and private runtime state.
Its durable journal is /var/lib/console-mcp-ownership/transaction.json.
Do not remove or overwrite a surviving journal, retry an ambiguous operation,
or treat a missing journal as proof that all historical ACLs were retired.
Preserve inode/metadata verification, rollback and concurrency denials.

## Non-mutating local regression

Run from the Infrastructure repository root, as the engineering user, without
sudo (ACL tools must already be installed):

```sh
bash -n provision/workspace-ownership.sh
node qualification/workspace-ownership-regression.mjs
python3 -B qualification/ownership-preflight-regression.py
python3 -B qualification/ownership-real-acl-regression.py
python3 -B qualification/ownership-multitarget-regression.py
```

These use isolated test fixtures; they neither authorize nor execute a
production ownership migration. Source provenance and earlier operating
instructions are retained in Console Git history at
[83e763c4](https://github.com/smartresponsor/console-mcp/blob/83e763c401a632f66df21b89e5b9d3b3d634cb92/ops/ubuntu/WORKSPACE-OWNERSHIP.md).
The target engineering path is native Git/file operations as alex with
scoped service identities, not ACL handoffs.
