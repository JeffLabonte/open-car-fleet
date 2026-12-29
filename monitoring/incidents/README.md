# Incident records

Incident lifecycle records are append-only JSONL and contain operational
timestamps only. The required fields are `incident_id`, `service`,
`started_at`, `detected_at`, `acknowledged_at`, `mitigated_at`,
`recovered_at`, and `closed_at`. Use `recurrence_of` to link a recurring
incident and `error_budget_impact_seconds` for SLO accounting.

Do not store user identifiers, request bodies, VINs, email addresses, tokens,
or raw log messages in this file. Run `scripts/incident_metrics.py` to produce
Prometheus textfile metrics for the private monitoring stack.
