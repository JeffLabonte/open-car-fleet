<!-- docs-review: 2026-12-28 -->

# Deployment ledger and DORA measures

Production deployments append immutable JSON Lines events to
`/var/lib/open-car-fleet/deployments.jsonl`. The Ansible deployment records a
planned event before Compose changes and a completed event after Django
readiness succeeds. Each event includes the service, environment, release,
commit SHA, first-commit timestamp, planned/hotfix/rollback flags, incident
reference, lifecycle timestamps, outcome, and verification result.

Rollback is never an edit. It is a new event with `rollback=true` and
`rollback_reference` pointing to the failed deployment. This preserves the
failed row for change-fail and recovery calculations.

The generated Prometheus metrics are grouped by service and environment:

- change lead time: first commit to live in production;
- deployment frequency: completed production deployments;
- failed deployment recovery time: failed completion to linked rollback;
- change fail rate: failed deployments divided by completed deployments;
- deployment rework rate: rollback events divided by completed deployments.

CI retries, staging releases, no-op reconciliations, and developer identity
fields are excluded. These measures are for service health and delivery-system
improvement, not individual ranking.
