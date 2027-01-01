# AWS infrastructure

Provider-specific infrastructure integration. Use the existing AWS CLI and operator-provisioned AWS credential chain. This directory does not own application secret values, bearer token generation, application-level rotation policy, or consumer environment injection.

## Phase 1: read-only qualification

Prerequisites: Python 3.10+, AWS CLI v2, a trusted local AWS profile and an operator-reviewed endpoint/credential configuration. Run from the infrastructure repository root on Linux or Windows:

    python -m aws.identity.status --profile PROFILE --region REGION --expected-account ACCOUNT_ID --expected-role ROLE_NAME

On Linux, use `python3` if required. Add `--secret-id NON_SECRET_REFERENCE` once per authorized target to inspect metadata and stage labels without reading values. References and account/role settings are site-local inputs; never commit production settings here. References may appear in command-line history and AWS service logs; do not pass secret values.

The command verifies an assumed-role session against the explicit expected account and role before requesting metadata. Full secret ARNs must match the expected account and region, and AWSCURRENT/AWSPREVIOUS must not identify the same version. Only STS GetCallerIdentity and Secrets Manager DescribeSecret are admitted. It does not read secret values, issue long-lived keys, rotate secrets, modify IAM, or test that the consumer can retrieve a value. Stage metadata alone does not guarantee that a version contains a value. A successful identity check does not prove how the underlying credential chain was provisioned; verify Roles Anywhere certificate custody and configuration separately.

Exit codes: 0 qualified for the requested read-only checks; 1 identity/metadata/CLI diagnostic failure; 2 invalid input. Raw CLI stderr is not returned to callers. No AWS profile creation or service restart.

Tests (offline, mocked AWS CLI):

    python -m unittest discover -s aws/tests -v

## Responsibility and migration

- `transport/`: constrained calls to existing AWS CLI, no arbitrary raw command forwarding.
- `identity/`: AWS workload identity and non-value qualification.
- Future AWS-specific policies, provider contracts and platform provisioning belong here; do not add empty subsystem directories before their implementation exists.
- Provider-neutral secret resolution, lifecycle and consumer delivery belong in the canonical secret-management component. Consumer declarations and compatibility logic belong with their owning consumers.
- Preserve legacy startup integrations until explicit migration and qualification. No plaintext credential cache, secret material in CLI arguments, automatic live rotation or forced cleanup in this phase.

No private keys, actual secret values, production site configuration, or runtime cache may be committed to this public repository.


## Phase 2: local provider read contract

This provider slice keeps the Phase 1 status CLI **metadata only**. It also offers
a Python 3.10+ library contract for an explicitly authorized local application
(e.g. Vaulting) running on Windows or Linux. It has no secret-bearing CLI/MCP
command, stdout protocol, JSON encoder, environment injection, or disk-cache
implementation.

    from aws.transport.secrets import AwsSecretReader
    reader = AwsSecretReader(profile=PROFILE, region=REGION,
                             expected_account=ACCOUNT_ID, expected_role=ROLE_NAME)
    # Only inside the trusted local application:
    result = reader.read_text(reference, stage="AWSCURRENT")
    # result.value is sensitive. Deliver locally, never print/log/serialize it.
    # result.version_id and result.stage identify the returned version.

Use the same owner-approved, trusted AWS CLI v2 installation and local
credential chain. The selected profile must explicitly specify
**cli_history = disabled**, checked using a fixed local AWS CLI configuration
query before retrieval. The AWS CLI optional history can record entire API
response bodies ([AWS data protection](https://docs.aws.amazon.com/cli/latest/userguide/data-protection.html)).
An absent or unknown setting fails closed. This library does not edit the
profile or enable authentication.

Only AWSCURRENT and AWSPREVIOUS are supported; the version stage is always
sent explicitly. The expected assumed role/account is checked through STS
before every read. The returned secret ARN must match the expected account and
region; a requested full ARN or name must match exactly. The returned stage
and version ID must be valid and current/previous may not occupy one version. SecretBinary is intentionally unsupported; no
fallback to a different stage or identity is allowed. IAM policy must limit
the reader to the appropriate secret references; the approved references in
local consumer configuration are not a general-purpose authorization broker.
The trusted profile and CLI executable must remain stable across the
qualification and retrieval commands.

The library invokes AWS CLI via fixed argument lists, without a shell,
with timeout and captured/sanitized output. It passes only essential OS and
AWS credential-chain environment variables, not unrelated consumer variables,
custom endpoint overrides or AWS CLI history path overrides. No secret text
is put in CLI arguments or written to a cache. SecretVersion has redacted
string/repr and rejects pickle serialization. It is still sensitive
in-memory data: Python immutable strings cannot guarantee memory erasure, and
the caller must prevent dumps, logging or copying it out of the trusted
application. This code does not attest the underlying workload identity
certificate or prevent an independently configured credential helper from
recording its own diagnostics.

Vaulting owns provider-neutral validation, mapping, approved delivery,
consumer readiness, rotation planning and rollback policy. Consumers own
their declarations and dual-token behavior. Provider-specific rotation
transport remains a separate, explicitly qualified future slice; there are no
PutSecretValue, UpdateSecretVersionStage or cleanup calls here. No live
GetSecretValue is invoked by the offline tests.

Tests use synthetic data and mocked CLI on either OS:

    python -m unittest discover -s aws/tests -v

A real host's CLI/profile, role session, custody and consumer delivery need
separate qualification before cutover. Do not treat source tests as proof of
working live credentials or modify the existing Silver authorization solely
to pass this suite.

## Native provisioning

Use [the Roles Anywhere provisioning and qualification workflow](provision/roles-anywhere.md) to commission a distinct host identity on Linux or Windows before admitting the provider to live use.
