"""Read one authorized AWS SecretString in a local application process.

No command-line or MCP entry point; never serialize a SecretVersion.
The caller, AWS CLI and profile must share the operator's trusted boundary.
"""
from __future__ import annotations

import re

from aws.identity.status import _ACCOUNT, _ROLE, qualify
from aws.transport.cli import (
    AwsCli, AwsDiagnosticError, _SECRET_ARN, _classify, _json_response, _run_cli,
    _valid_secret_reference,
)

_STAGES = frozenset({"AWSCURRENT", "AWSPREVIOUS"})
_VERSION_ID = re.compile(r"[A-Za-z0-9_.-]{32,64}")


class SecretVersion:
    """Ephemeral local value. Its repr is redacted; no serialization API."""

    __slots__ = ("__value", "__version_id", "__stage")

    def __init__(self, value: str, version_id: str, stage: str):
        self.__value = value
        self.__version_id = version_id
        self.__stage = stage

    @property
    def value(self) -> str:
        """Return the string for local application delivery only, never logs."""
        return self.__value

    @property
    def version_id(self) -> str:
        return self.__version_id

    @property
    def stage(self) -> str:
        return self.__stage

    def __repr__(self) -> str:
        return "SecretVersion(<redacted>)"

    def __reduce_ex__(self, protocol: int) -> object:
        raise TypeError("SecretVersion must not be serialized")


class AwsSecretReader:
    """Provider-specific read boundary; does not decide lifecycle or delivery."""

    def __init__(self, profile: str, region: str, expected_account: str,
                 expected_role: str, timeout: int = 30):
        self._cli = AwsCli(profile, region, timeout)
        if (not isinstance(expected_account, str) or not _ACCOUNT.fullmatch(expected_account)
                or not isinstance(expected_role, str) or not _ROLE.fullmatch(expected_role)):
            raise AwsDiagnosticError("INVALID_EXPECTED_IDENTITY")
        self._expected_account = expected_account
        self._expected_role = expected_role

    def _check_arn(self, arn: object) -> None:
        match = _SECRET_ARN.fullmatch(arn) if isinstance(arn, str) else None
        if match is None:
            raise AwsDiagnosticError("INVALID_SECRET_ARN")
        if match.group(1) != self._cli.region or match.group(2) != self._expected_account:
            raise AwsDiagnosticError("SECRET_IDENTITY_MISMATCH")

    def _history_disabled(self) -> None:
        # AWS CLI optional history stores API request/response bodies. Require
        # an explicitly disabled setting in this owner-managed profile, rather
        # than risk a local plaintext history entry. No settings are changed.
        result = _run_cli(self._cli.profile, self._cli.region, self._cli.timeout,
                          ["configure", "get", "cli_history"])
        if result.returncode != 0 or result.stdout.strip().lower() != "disabled":
            raise AwsDiagnosticError("CLI_HISTORY_NOT_DISABLED")

    def read_text(self, secret_id: str, stage: str = "AWSCURRENT") -> SecretVersion:
        """Retrieve one explicit stage after fail-closed identity qualification.

        Secret references must be approved non-secret identifiers supplied by
        a local consumer configuration. This is not an authorization broker.
        """
        try:
            return self._read_text(secret_id, stage)
        except AwsDiagnosticError as error:
            code = error.code
        except Exception:
            code = "AWS_PROVIDER_ERROR"
        # Do not retain the original exception, raw CLI output or the
        # private retrieval frame on the outward exception chain.
        raise AwsDiagnosticError(code) from None

    def _read_text(self, secret_id: str, stage: str) -> SecretVersion:
        if not isinstance(stage, str) or stage not in _STAGES:
            raise AwsDiagnosticError("INVALID_SECRET_STAGE")
        if not _valid_secret_reference(secret_id):
            raise AwsDiagnosticError("INVALID_SECRET_REFERENCE")
        if secret_id.startswith("arn:"):
            self._check_arn(secret_id)
        self._history_disabled()
        report, code = qualify(self._cli, self._expected_account, self._expected_role, [])
        if code or report.get("identity_verified") is not True:
            raise AwsDiagnosticError(report.get("status", "IDENTITY_UNVERIFIED"))

        result = _run_cli(
            self._cli.profile, self._cli.region, self._cli.timeout,
            ["secretsmanager", "get-secret-value", "--secret-id", secret_id,
             "--version-stage", stage],
        )
        if result.returncode:
            raise AwsDiagnosticError(_classify(result.stderr))
        data = _json_response(result)
        self._check_arn(data.get("ARN"))
        if secret_id.startswith("arn:") and data["ARN"] != secret_id:
            raise AwsDiagnosticError("SECRET_REFERENCE_MISMATCH")
        # Reject a mismatching response even if the requested ref was a name.
        if not secret_id.startswith("arn:") and data.get("Name") != secret_id:
            raise AwsDiagnosticError("SECRET_REFERENCE_MISMATCH")
        stages = data.get("VersionStages")
        version_id = data.get("VersionId")
        if (not isinstance(stages, list) or not all(isinstance(x, str) for x in stages)
                or len(set(stages)) != len(stages) or _STAGES.issubset(stages)
                or stage not in stages or not isinstance(version_id, str)
                or not _VERSION_ID.fullmatch(version_id)):
            raise AwsDiagnosticError("INVALID_SECRET_VERSION")
        if data.get("SecretBinary") is not None:
            raise AwsDiagnosticError("SECRET_BINARY_UNSUPPORTED")
        value = data.get("SecretString")
        if not isinstance(value, str) or not value:
            raise AwsDiagnosticError("SECRET_TEXT_UNAVAILABLE")
        try:
            valid_size = len(value.encode("utf-8")) <= 65536
        except UnicodeError:
            valid_size = False
        if not valid_size:
            raise AwsDiagnosticError("INVALID_SECRET_TEXT")
        return SecretVersion(value, version_id, stage)
