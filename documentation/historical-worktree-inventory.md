# Historical worktree preservation inventory — Wave A.5

MCPEX #583. Independent Infrastructure inventory. Reuses the existing
git-reconciliation query contract. No prune, remove, reset, checkout, GC,
fetch, ref creation or runtime activation. Run only as the engineering owner
against trusted local Git repositories, not arbitrary untrusted Git configs.
Git status can consult repository-specific filters; this is not an isolation
sandbox.

    python3 -I -B inventory/historical-worktree-inventory.py --root /home/alex/smartresponse

Discovery covers the root and immediate children of root, mcp, mcp/looping
and deployments; does not follow symlink aliases or recursively inspect
dependency trees. Linked registrations are read from Git, including hidden and
missing paths. Present worktrees outside root are recorded but not status-scanned.
Other linked-marker discoveries are listed separately. Inaccessible directories
and failed repository queries are not interpreted as empty.

Each registration is classified by presence, registered HEAD, branch/detached,
lock/prunable flag, ownership, dirty state (tracked plus untracked grouped
records), common Git directory identity, count of commits outside locally
cached origin/master, and containing local head/remote/tag refs. The commit
count is per registration; overlapping histories must not be summed. Ref
reachability is not backup or remote freshness. No containing ref is a strong
preservation signal, not proof of unique object storage. Ignored files,
reflogs, stash, in-progress operations and other Git refs are not exhaustively
inspected. Registration/base drift invalidates the repository observation.

Runtime observation is intentionally narrow: running system service
ExecStart/WorkingDirectory/RootDirectory path tokens and visible /proc
cwd/exe/root links, including resolvable aliases. No raw argv, environment,
credentials, browser content or service logs returned. Does not inspect open
file descriptors, all user services, config includes, dependency graphs,
namespaces or inaccessible processes. No reference found is NOT proof of
absence. Never use the report as cleanup/activation admission.

Preserve every registration and source until independently reviewed:
dirty/unreadable trees require content custody; detached/unreferenced commits
require durable reachable refs or verified bundle before any future cleanup;
runtime-referenced trees require a separate dependency transition; missing or
prunable registrations require metadata and history review, not automatic
prune. All results have preservationRequired=true, cleanupAuthorized=false.

Tests: python3 -I -B inventory/historical-worktree-inventory-regression.py.
