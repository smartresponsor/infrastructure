# AWS infrastructure

Provider-specific infrastructure integration. Use the existing AWS CLI and operator-provisioned AWS credential chain. This directory does not own application secret values, bearer token generation, application-level rotation policy, or consumer environment injection.

## Phase 1: read-only qualification

Prerequisites: Python 3.10+, AWS CLI v2, a trusted local AWS profile and an operator-reviewed endpoint/credential configuration. Run from the infrastructure repository root on Linux or Windows:

    python -m aws.identity.status --profile PROFILE --region REGION --expected-account ACCOUNT_ID --expected-role ROLE_NAME

On Linux, use `python3` if required. Add `--secret-id NON_SECRET_REFERENCE` once per authorized target to inspect metadata and stage labels without reading values. References and account/role settings are site-local inputs; never commit production settings here. References may appear in command-line history and AWS service logs; do not pass secret values.

The command verifies an assumed-role session against the explicit expected account and role before requesting metadata. Only STS GetCallerIdentity and Secrets Manager DescribeSecret are admitted. It does not read secret values, issue long-lived keys, rotate secrets, modify IAM, or test that the consumer can retrieve a value. Stage metadata alone does not guarantee that a version contains a value. A successful identity check does not prove how the underlying credential chain was provisioned; verify Roles Anywhere certificate custody and configuration separately.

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
