# Native Roles Anywhere provisioning and qualification

This is a provider-specific operator workflow for a new Linux or Windows workload identity. It does not create a trust anchor, duplicate an existing private key, modify IAM policies, retrieve application secret values, or rotate secrets. Use the current authorized CA and explicitly approved AWS account/reader role. Keep private site inputs outside Git.

## 1. Install verified vendor executables

- Linux x86-64: use a pinned AWS CLI v2 release from the AWS CLI distribution; verify its PGP signature using the AWS CLI Team certificate fingerprint documented by AWS before extracting/installing. Record the archive SHA-256, CLI version and signer fingerprint. Obtain the Roles Anywhere credential helper for the correct architecture and verify the vendor-published SHA-256. Install both in an administrator-controlled directory, with no writable executable search-path components.
- Windows: use a pinned AWS CLI v2 MSI and Roles Anywhere helper for the correct architecture, verify the publisher's Authenticode signature and the documented helper SHA-256, then install into an administrator-controlled directory. Do not overwrite a working workload's CLI/profile solely to qualify a new release.
- Python 3.10+ is required by the existing local provider library. Both operating systems run the same tests. Keep the exact provider release immutable and separate from the host-specific profile.

Vendor references: [AWS CLI install](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html), [pinned CLI releases](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-version.html), [credential helper and checksums](https://docs.aws.amazon.com/rolesanywhere/latest/userguide/credential-helper.html).

## 2. Commission a distinct workload certificate

1. Generate the workload private key on its intended host or authorized hardware keystore, with an owner/service-scoped ACL. Generate a CSR with the subject specified by the existing role's trust policy. Do not copy another machine's leaf private key or CA private key.
2. Send only the CSR to the existing authorized CA issuer. Obtain the public signed leaf and any required intermediates. Check the leaf public key matches the workload key, expiry, chain and intended subject; compare the trusted CA to the authorized AWS trust anchor. An independently created self-signed cert is not a substitute.
3. Verify the authorized Roles Anywhere profile, trust anchor, reader role and account before creating the local profile. If the issuer, role conditions, CA or approved account is unknown, stop at CSR preparation; do not register a new trust anchor to make enrollment succeed.
4. The owner provisions the profile in a protected host-local AWS config, under the actual workload identity. Set `cli_history = disabled` explicitly. The credential helper's `credential-process` command uses an absolute executable path and exact local certificate/key path or approved OS keystore selector, and the reviewed trust-anchor, profile and role ARNs. See [AWS credential_process](https://docs.aws.amazon.com/sdkref/latest/guide/access-rolesanywhere.html). Do not store long-lived AWS access keys in a default profile, use `update` to materialize temporary credentials, or log credential-process JSON.

Example only (all placeholders, not a deployable site configuration; use the platform's supported path quoting and approved local profile):

```ini
[profile example-workload-reader]
region = us-east-2
cli_history = disabled
credential_process = "/absolute/path/aws_signing_helper" credential-process --certificate "/protected/path/leaf.pem" --private-key "/protected/path/leaf.key" --trust-anchor-arn TRUST_ANCHOR_ARN --profile-arn ROLES_ANYWHERE_PROFILE_ARN --role-arn READER_ROLE_ARN
```

On Windows, use absolute Windows executable and certificate/keystore paths with the correct ACLs, not Linux paths or a machine-specific path embedded in source. Use an owner-reviewed config and exclude it from Git. Intended role policies should limit both account/region and authorized secret references; grant no writer actions to reader-only workload identities.

## 3. Verify before admitting consumers

Run the existing `aws.identity.status` metadata-only diagnostic under the newly provisioned workload identity, passing the expected account and role from approved site configuration, not an identity discovered from an untrusted session. Run it first without secret references, then for explicitly authorized references only. Record status and counts, not any secret values.

```text
python -m aws.identity.status --profile PROFILE --region REGION --expected-account ACCOUNT_ID --expected-role ROLE_NAME
python -m unittest discover -s aws/tests -v
```

A successful STS result does not by itself prove the application can retrieve the configured secret. Consumer delivery and the dual-version lifecycle must be qualified in Vaulting and each consumer, using synthetic fixtures first, then specifically authorized test references. Keep old working identities and startup integrations unchanged until parity, rollback, and independent consumer readiness are demonstrated. Reader qualification does not authorize live rotation. Never clean up prior stages or revoke the legacy certificate during a failed test.

If Gold or Silver reports `UNTRUSTED_SIGNING_CERTIFICATE`, diagnose the leaf key/chain/expiry and reviewed AWS trust-anchor CA; do not replace the working trust anchor or copy an already working identity from another host. Maintain the identity inventory and evidence privately.

