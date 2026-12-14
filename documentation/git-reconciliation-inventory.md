# Git reconciliation inventory

Canonical Infrastructure owns read-only Git inventory, while Repo Facade retains Git
operations and Deployment retains release workflows. This utility consolidates the
reusable observation portion of Console's historical `git-integration-delta-audit.ps1`,
`git-master-integration-preflight.ps1`, `git-master-remaining-patches.ps1` and
`git-remaining-rebase-diagnostic.ps1`. The old scripts are not replayed or deleted.

Run as the canonical repository owner:

    python3 -I -B inventory/git-reconciliation.py --repo /absolute/repository/path

Reports compare exact local HEAD with the locally cached origin/master ref, with
status counts and worktree count. They omit filenames, diffs, commit subjects,
credentials and remote URLs. A missing ref, Git warning, or changed observation
is not a clean result. No fetch, stage, commit, checkout, merge, rebase, or cleanup.
Remote freshness, patch equivalence, full worktree evidence and writer exclusion
are not established. Never treat the report as merge or execution admission.

Qualification: `python3 -I -B inventory/git-reconciliation-regression.py`.
