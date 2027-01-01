"""Constrained AWS CLI diagnostics and private provider transport helpers."""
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
# A secret name is not a URI. Reject file:// and fileb://, which the CLI
# otherwise interprets as local parameter-file indirection.
_SECRET_ARN = re.compile(r"arn:[a-z0-9-]+:secretsmanager:([a-z0-9-]+):([0-9]{12}):secret:[A-Za-z0-9/_+=.@-]+")
_SECRET_NAME = re.compile(r"[A-Za-z0-9/_+=.@-]{1,512}")


def _valid_secret_reference(reference: object) -> bool:
    return (isinstance(reference, str) and len(reference) <= 2048
            and not reference.startswith("-")
            and (_SECRET_NAME.fullmatch(reference) is not None
                 or _SECRET_ARN.fullmatch(reference) is not None))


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



# The library uses an owner-managed, trusted local AWS CLI/configuration.
# Never forward a consumer's arbitrary environment wholesale to that CLI.
_OS_ENV = frozenset({
    "PATH", "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA",
    "LOCALAPPDATA", "SYSTEMROOT", "WINDIR", "COMSPEC", "PATHEXT",
    "TEMP", "TMP", "TMPDIR", "USER", "USERNAME", "LANG", "LC_ALL",
    "LC_CTYPE", "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME",
})
_AWS_CHAIN_ENV = frozenset({
    "AWS_CONFIG_FILE", "AWS_SHARED_CREDENTIALS_FILE", "AWS_CA_BUNDLE",
    "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN",
    "AWS_SECURITY_TOKEN", "AWS_WEB_IDENTITY_TOKEN_FILE", "AWS_ROLE_ARN",
    "AWS_ROLE_SESSION_NAME", "AWS_EC2_METADATA_DISABLED",
})


def _environment() -> dict[str, str]:
    # Compare case-insensitively for native Windows environment semantics.
    allowed = _OS_ENV | _AWS_CHAIN_ENV
    env = {k: v for k, v in os.environ.items() if k.upper() in allowed}
    env.update({
        "AWS_PAGER": "",
        "AWS_CLI_AUTO_PROMPT": "off",
        "AWS_IGNORE_CONFIGURED_ENDPOINT_URLS": "true",
        "AWS_CLI_FILE_ENCODING": "UTF-8",
        # The AWS CLI JSON formatter writes UTF-8 on a subprocess pipe.
        "PYTHONIOENCODING": "utf-8",
    })
    return env


def _run_cli(profile: str, region: str, timeout: int, arguments: list[str]) -> subprocess.CompletedProcess[str]:
    """Private helper: only validated, constant-command provider callers use it."""
    env = _environment()
    executable = shutil.which("aws.exe" if os.name == "nt" else "aws",
                              path=env.get("PATH") or env.get("Path"))
    if not executable:
        raise AwsDiagnosticError("AWS_CLI_NOT_FOUND")
    command = [
        executable, *arguments, "--profile", profile, "--region", region,
        "--output", "json", "--no-cli-pager", "--no-cli-auto-prompt",
    ]
    try:
        return subprocess.run(
            command, shell=False, capture_output=True, text=True,
            encoding="utf-8", errors="strict", timeout=timeout,
            env=env, stdin=subprocess.DEVNULL, check=False,
        )
    except subprocess.TimeoutExpired:
        code = "AWS_CLI_TIMEOUT"
    except UnicodeError:
        code = "INVALID_AWS_RESPONSE"
    except OSError:
        code = "AWS_CLI_START_FAILED"
    # Raise outside the exception handler so a TimeoutExpired carrying raw
    # stdout/stderr is not retained on the returned diagnostic exception.
    raise AwsDiagnosticError(code) from None


def _json_response(result: subprocess.CompletedProcess[str]) -> dict[str, Any]:
    try:
        data = json.loads(result.stdout)
    except (TypeError, ValueError):
        data = None
    if not isinstance(data, dict):
        raise AwsDiagnosticError("INVALID_AWS_RESPONSE")
    return data


@dataclass(frozen=True)
class AwsCli:
    profile: str
    region: str
    timeout: int = 30

    def __post_init__(self) -> None:
        if not isinstance(self.profile, str) or not _PROFILE.fullmatch(self.profile):
            raise AwsDiagnosticError("INVALID_PROFILE")
        if not isinstance(self.region, str) or not _REGION.fullmatch(self.region):
            raise AwsDiagnosticError("INVALID_REGION")
        if type(self.timeout) is not int or not 1 <= self.timeout <= 120:
            raise AwsDiagnosticError("INVALID_TIMEOUT")

    def _read(self, operation: str, secret_id: str | None = None) -> dict[str, Any]:
        # Do not accept arbitrary service, operation or CLI argument lists.
        if operation == "identity" and secret_id is None:
            arguments = ["sts", "get-caller-identity"]
        elif operation == "metadata" and secret_id is not None:
            if not _valid_secret_reference(secret_id):
                raise AwsDiagnosticError("INVALID_SECRET_REFERENCE")
            arguments = [
                "secretsmanager", "describe-secret", "--secret-id", secret_id,
                "--query",
                "{RotationEnabled:RotationEnabled,VersionIdsToStages:VersionIdsToStages,DeletedDate:DeletedDate}",
            ]
        else:
            raise AwsDiagnosticError("OPERATION_NOT_ALLOWED")

        result = _run_cli(self.profile, self.region, self.timeout, arguments)
        if result.returncode:
            raise AwsDiagnosticError(_classify(result.stderr))
        return _json_response(result)

    def caller_identity(self) -> dict[str, Any]:
        return self._read("identity")

    def describe_secret_metadata(self, secret_id: str) -> dict[str, Any]:
        return self._read("metadata", secret_id)
