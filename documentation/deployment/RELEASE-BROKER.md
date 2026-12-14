# Release broker — historical disposition

MCPEX M9 retires managed owner authority issuance. Do not install, enable,
or reauthorize the historical broker to deploy a new candidate. The original
bootstrap instructions, policy schema and transaction protocol remain at
[Infrastructure d7acca6d](https://github.com/smartresponsor/infrastructure/blob/d7acca6d95a999c7ee7fbb704f4bf5137d6ee32a/documentation/deployment/RELEASE-BROKER.md)
for historical receipt interpretation only.

The existing Deployment controller owns prepare, validate, apply and
recover. Its direct CLI has fixture coverage in
[Deployment PR #8](https://github.com/smartresponsor/deployment/pull/8).
Native qualification of a protected installed release remains required.
Use exact source, registry and checkpoint bindings and independent
activation admission; do not substitute an owner lease or skip admission.
No new production deployment is authorized by this source retirement.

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
The old broker socket is not a release store. Installed legacy artifacts
are not removed by this source change.
