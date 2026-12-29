# Deployment ledger

`record-deployment.py` appends immutable JSON Lines events to the host ledger
at `/var/lib/open-car-fleet/deployments.jsonl`. A planned event, a live event,
and a completion or failure event share a `deployment_id`; rollback is always a
new event linked by `rollback_reference` and never edits the failed row.

Only production deployment completion events contribute to the DORA report.
Staging releases, CI retries, no-op reconciliations, and developer identity
fields are excluded. Metrics are grouped by `service` and `environment`.
