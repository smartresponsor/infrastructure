# Release Broker — independent deployment infrastructure

## Target architecture

KEEP and refactor the existing Release Broker at
`mcp/deployment/broker/release-broker.py`. Its policy, provisioning and
service definitions belong to Infrastructure; Console is a consumer,
not the administrative implementation. Single engineering ownership
(alex) removes runner-to-runner ownership transfer, not the privileged
release execution boundary.

Retain authenticated peer admission, explicit operation authorization,
exact source SHA, protected registry/checkpoint identity, durable
transaction receipts, lock exclusion, independent activation admission,
no replay and rollback. Direct Deployment controller CLI qualification
(Deployment PR #8) complements the Broker; it does not replace it.
Do not add another broker or widen Console privileges.

The existing Broker has a transaction route without an authorizationLease.
Qualify it with actual canonical operators and independent paired activation
admission before future installation or enablement. Preserve historical
owner-bound receipts, but do not grant fresh authority through the retired
acquire, renewal, successor, or managed phase issuance paths. Ordinary
authorized Git/file execution does not require the Release Broker.

The old runtime is disabled pending qualification and historical disposition.
This is a temporary hold, not retirement of the Broker capability.
No production deployment or enablement is authorized by this document.
Original bootstrap instructions are archived at
[Infrastructure d7acca6d](https://github.com/smartresponsor/infrastructure/blob/d7acca6d95a999c7ee7fbb704f4bf5137d6ee32a/documentation/deployment/RELEASE-BROKER.md);
do not use the old ownership setup to enable the new architecture.

## Historical ownership disposition

The installed root-only owner provisioner retains historical inspection
and explicit retirement routes. Inspect-validate and inspect-recover-validate
collect observations without policy mutation. Apply-validate,
apply-recover-validate, acquisition, renewal and activation issuance
are retired. Existing historical markers remain readable. Legacy release,
terminal release and abandonment retain exact witnessed archival requirements.
An expired lease is not proof of disposition. Do not rerun an interrupted
transaction or erase, overwrite or relabel old receipts. Broker status
unavailable is not proof that no historical state exists.

Retain the original protected broker policy, broker-runs, broker-transactions,
registry, journal, rollback checkpoints and matching operator versions
until a separate historical disposition has been recorded. Do not execute
mutable engineering source as root. Controller recovery must use the
original transaction journal, not a newly issued owner lease.
The Watchdog retains cooperative exclusion through the deployment lock,
registry/journal consistency and existing maintenance opt-ins; do not
disable it or bypass genuine deployment admission.

Physical releases remain under /opt/console-mcp-deploy/releases/<full-sha>/.
The broker socket is not a release store. Installed historical artifacts
are retained until verified migration and evidence disposition.
