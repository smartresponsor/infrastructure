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
allowed-check policy, and a range scanner invoked by its reusable workflow.
Keep those consumers and their tests until independently qualified source
selection exists. The stronger canonical fleet contract is not yet the
Console allowed-check implementation.

Browser MCP and Looping reference the Console reusable workflow, but
their inspected master trees do not contain tool/security-scan-range.sh.
A reusable workflow checks out the calling repository by default. Those
paths therefore require correction and actual CI acceptance; this is not
evidence of successful fleet CI. Do not introduce a broad PAT, remove a
required check, or change check names to work around private-repository
access. Keep read-only permissions, exact range, scanner versions and
checkout credentials disabled. Review a pinned Infrastructure action or
equivalent trusted workflow source with explicit caller access first.

The old Console workspace scanner is historical: it could report success
from exit code alone, including skipped/empty coverage. Its source and
older targeted scan controls are preserved at Console 8e714462. It is not
a replacement for the canonical scanner. No historical scan receipt is
reinterpreted. Actual Gitleaks/Semgrep runs and CI were not qualified by
this offline migration.
