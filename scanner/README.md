# Canonical security scanners

Run the existing scanner scripts from reviewed Infrastructure source.
Select the absolute repository or fleet root explicitly. A local scan
does not grant write, deployment or activation authority.

    pwsh -NoProfile -NonInteractive -File scanner/security-scan.ps1 -Repository /absolute/repository
    pwsh -NoProfile -NonInteractive -File scanner/security-scan-fleet.ps1 -Root /absolute/workspace

Fleet reports fail on empty discovery, invalid or mismatched child receipts,
missing history witness (unless explicitly using NoHistory), absent
Semgrep coverage, findings, scanner errors or nonzero exit. Directory
reparse points are not traversed. Existing repository-origin selection
and throttle remain. No Git trust exceptions or credentials are added.

Offline qualification from Infrastructure:

    node --test scanner/security-scan-regression.mjs
    node --test scanner/security-scan-fleet-regression.mjs
    python3 -I -B scanner/m3-security-scan-range-regression.py

For the last command set CONSOLE_MCP_SECURITY_WORKFLOW to the absolute
reviewed consumer workflow. Fixtures do not scan real repository content.

## Transitional consumers

Console still has local single/fleet scanner copies selected by npm and
allowed-check policy. Keep these consumers and tests until independently
qualified source selection exists. The stronger canonical fleet contract
is not yet the Console allowed-check implementation.

The public Console reusable workflow publishes the exact bytes of
scanner/security-scan-range.sh in one YAML anchor, used by both jobs.
Infrastructure is private; Browser MCP, Looping and Console are public.
This publication avoids additional checkout, tokens or repository access.
Only the already-public range script bytes are published, not private
Infrastructure content. The original caller-local range dependency is
removed. No caller workflow references, job names, permissions, versions,
range input expressions or checkout settings change.

To update the publication, review the canonical script first, then update
the anchored block after its fixed set -- "$SCAN_MODE" prefix and the
SHA-256 comment in the existing public workflow. Review the exact diff.
The canonical range regression (requires PyYAML) checks decoded block
bytes, digest, job configuration and both scanners' command behavior
against the canonical script using disposable Git repositories and fake
scanner executables. It does not use real scanner content or GitHub
credentials. Run the regression against the exact proposed public
workflow before publication. Native Actions acceptance is still required;
no cloud job was dispatched by this migration.

The old Console workspace scanner is historical: it could report success
from exit code alone, including skipped/empty coverage. Its source and
older targeted scan controls are preserved at Console 8e714462. It is not
a replacement for the canonical scanner. No historical scan receipt is
reinterpreted. Actual Gitleaks/Semgrep runs and CI were not qualified by
this offline migration.
