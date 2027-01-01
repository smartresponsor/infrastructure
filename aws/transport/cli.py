"""AWS CLI transport limited to non-value, read-only diagnostic operations."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any

_PROFILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.@+-]{0,127}")
_REGION = re.compile(r"[a-z]{2}(?:-[a-z0-9]+)+-[0-9]+")
_SECRET_ID = re.compile(r"[A-Za-z0-9/_+=.@:-]{1,2048}")


class AwsDiagnosticError(Exception):
    """Stable diagnostic code; never forward raw CLI output."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _classify(stderr: str) -> str:
    lower = stderr.lower()
    if "untrusted signing certificate" in lower:
        return "UNTRUSTED_SIGNING_CERTIFICATE"
    if "expiredtoken" in lower or "expired token" in lower:
        return "CREDENTIALS_EXPIRED"
    if "accessdenied" in lower or "access denied" in lower:
        return "ACCESS_DENIED"
    if "unable to locate credentials" in lower or "error when retrieving credentials" in lower:
        return "CREDENTIALS_UNAVAILABLE"
    if "resourcenotfoundexception" in lower:
        return "RESOURCE_NOT_FOUND"
    if "could not connect" in lower or "endpointconnectionerror" in lower:
        return "ENDPOINT_UNREACHABLE"
    return "AWS_CLI_ERROR"


@dataclass(frozen=True)
class AwsCli:
    profile: str
    region: str
    timeout: int = 30

    def __post_init__(self) -> None:
        if not _PROFILE.fullmatch(self.profile):
            raise AwsDiagnosticError("INVALID_PROFILE")
        if not _REGION.fullmatch(self.region):
            raise AwsDiagnosticError("INVALID_REGION")
        if not 1 <= self.timeout <= 120:
            raise AwsDiagnosticError("INVALID_TIMEOUT")

    def _read(self, operation: str, secret_id: str | None = None) -> dict[str, Any]:
        # Do not accept arbitrary service, operation or CLI argument lists.
        if operation == "identity" and secret_id is None:
            arguments = ["sts", "get-caller-identity"]
        elif operation == "metadata" and secret_id is not None:
            if not _SECRET_ID.fullmatch(secret_id) or secret_id.startswith("-"):
                raise AwsDiagnosticError("INVALID_SECRET_REFERENCE")
            arguments = [
                "secretsmanager", "describe-secret", "--secret-id", secret_id,
                "--query",
                "{RotationEnabled:RotationEnabled,VersionIdsToStages:VersionIdsToStages,DeletedDate:DeletedDate}",
            ]
        else:
            raise AwsDiagnosticError("OPERATION_NOT_ALLOWED")

        executable = shutil.which("aws")
        if not executable:
            raise AwsDiagnosticError("AWS_CLI_NOT_FOUND")

        command = [
            executable, *arguments, "--profile", self.profile, "--region", self.region,
            "--output", "json", "--no-cli-pager", "--no-cli-auto-prompt",
        ]
        # The operator's configured AWS credential chain is used. No credentials
        # are extracted or printed here. Prevent paging/interactive prompts and
        # configured custom endpoints on CLI versions supporting this setting.
        environment = {
            **os.environ,
            "AWS_PAGER": "",
            "AWS_CLI_AUTO_PROMPT": "off",
            "AWS_IGNORE_CONFIGURED_ENDPOINT_URLS": "true",
        }
        try:
            result = subprocess.run(
                command, shell=False, capture_output=True, text=True,
                encoding="utf-8", errors="replace", timeout=self.timeout,
                env=environment, check=False,
            )
        except subprocess.TimeoutExpired:
            raise AwsDiagnosticError("AWS_CLI_TIMEOUT") from None
        except OSError:
            raise AwsDiagnosticError("AWS_CLI_START_FAILED") from None
        if result.returncode:
            raise AwsDiagnosticError(_classify(result.stderr))
        try:
            data = json.loads(result.stdout)
        except ValueError:
            raise AwsDiagnosticError("INVALID_AWS_RESPONSE") from None
        if not isinstance(data, dict):
            raise AwsDiagnosticError("INVALID_AWS_RESPONSE")
        return data

    def caller_identity(self) -> dict[str, Any]:
        return self._read("identity")

    def describe_secret_metadata(self, secret_id: str) -> dict[str, Any]:
        return self._read("metadata", secret_id)
