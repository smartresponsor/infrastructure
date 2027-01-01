"""Explicit workload identity qualification; never read or mutate secret values."""
from __future__ import annotations

import argparse
import json
import re
from typing import Any

from aws.transport.cli import AwsCli, AwsDiagnosticError, _SECRET_ARN, _valid_secret_reference

_ACCOUNT = re.compile(r"[0-9]{12}")
_ROLE = re.compile(r"[A-Za-z0-9_+=,.@-]{1,64}")
_ROLE_ARN = re.compile(r"arn:[a-z0-9-]+:sts::([0-9]{12}):assumed-role/([A-Za-z0-9_+=,.@-]{1,64})/[^/\s]+")


def qualify(cli: AwsCli, account: str, role: str, references: list[str]) -> tuple[dict[str, Any], int]:
    if not _ACCOUNT.fullmatch(account) or not _ROLE.fullmatch(role):
        return {"ok": False, "status": "INVALID_EXPECTED_IDENTITY"}, 2
    try:
        identity = cli.caller_identity()
    except AwsDiagnosticError as error:
        return {"ok": False, "status": error.code}, 1

    account_actual = identity.get("Account")
    arn = identity.get("Arn")
    match = _ROLE_ARN.fullmatch(arn) if isinstance(arn, str) else None
    if not match or account_actual != account or match.group(1) != account or match.group(2) != role:
        # Do not echo an unexpected identity. Never query metadata on mismatch.
        return {"ok": False, "status": "IDENTITY_MISMATCH"}, 1

    rows = []
    for index, reference in enumerate(references, start=1):
        try:
            # A full secret ARN must agree with the qualified account/region.
            # Name references are scoped by the configured AWS profile.
            if not _valid_secret_reference(reference):
                raise AwsDiagnosticError("INVALID_SECRET_REFERENCE")
            if reference.startswith("arn:"):
                match = _SECRET_ARN.fullmatch(reference)
                if match is None or match.group(1) != cli.region or match.group(2) != account:
                    raise AwsDiagnosticError("SECRET_IDENTITY_MISMATCH")
            metadata = cli.describe_secret_metadata(reference)
            versions = metadata.get("VersionIdsToStages")
            if not isinstance(versions, dict) or not all(
                isinstance(stages, list) and all(isinstance(stage, str) for stage in stages)
                and len(set(stages)) == len(stages)
                for stages in versions.values()
            ):
                raise AwsDiagnosticError("INVALID_METADATA_RESPONSE")
            current_ids = {version for version, stages in versions.items() if "AWSCURRENT" in stages}
            previous_ids = {version for version, stages in versions.items() if "AWSPREVIOUS" in stages}
            current, previous = len(current_ids), len(previous_ids)
            available = (current == 1 and previous <= 1 and not current_ids & previous_ids
                         and not metadata.get("DeletedDate"))
            rows.append({
                "target": index, "ok": available,
                "status": "METADATA_OK" if available else "STAGE_STATE_UNQUALIFIED",
                "current_versions": current, "previous_versions": previous,
                "rotation_enabled": metadata.get("RotationEnabled") is True,
                "pending_deletion": bool(metadata.get("DeletedDate")),
            })
        except AwsDiagnosticError as error:
            rows.append({"target": index, "ok": False, "status": error.code})
    ok = all(row["ok"] for row in rows)
    return {
        "ok": ok, "status": "IDENTITY_OK" if ok else "METADATA_CHECK_FAILED",
        "identity_verified": True, "metadata": rows,
        "secret_values_read": False, "rotation_tested": False,
    }, 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", required=True)
    parser.add_argument("--region", required=True)
    parser.add_argument("--expected-account", required=True)
    parser.add_argument("--expected-role", required=True)
    parser.add_argument("--secret-id", action="append", default=[],
                        help="Optional non-secret reference; repeat for multiple metadata checks.")
    parser.add_argument("--timeout", type=int, default=30)
    args = parser.parse_args()
    try:
        cli = AwsCli(args.profile, args.region, args.timeout)
        report, exit_code = qualify(cli, args.expected_account, args.expected_role, args.secret_id)
    except AwsDiagnosticError as error:
        report, exit_code = {"ok": False, "status": error.code}, 2
    print(json.dumps(report, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
