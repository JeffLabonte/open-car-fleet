<!-- docs-review: 2026-12-29 -->

# FinOps, incidents, and capacity

External-call metrics use only provider, coarse feature, outcome, and duration.
They do not contain message bodies, addresses, credentials, tenant IDs, or
request identifiers. Cost allocation should use the resulting aggregate rates
and an independently approved provider price sheet.

Incident records are append-only JSONL under `monitoring/incidents/`. Use
`scripts/incident_metrics.py` to export MTTD, acknowledgement time, MTTR,
recurrence rate, and error-budget impact. Restore drills must be run against a
non-production snapshot and record restore success, duration, and the observed
data-loss window.

Grafana capacity and FinOps dashboards are provisioned in the private
monitoring stack. They are not published through public host ports; access is
through the Tailscale HTTPS path described in the deployment documentation.
