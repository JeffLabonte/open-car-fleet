<!-- docs-review: 2026-12-28 -->

# Service-level objectives

The initial application SLO is **99.9% availability over 30 days**. That
allows approximately **43.2 minutes of unavailability** in the rolling
30-day error budget.

## Availability SLI

The availability SLI is the fraction of all requests that do not have an
explicit server error, an implicit-invalid outcome, or a policy/SLO violation.
Client errors remain visible in the RED dashboard but do not consume the
availability budget because they represent invalid client requests rather than
service unavailability.

Successful-request latency is tracked separately with p50, p95, and p99
histograms. Failed-request latency and implicit-invalid outcomes remain
separate so a fast failure cannot hide a degraded user experience.

## Alert policy

Alerts use multi-window, multi-burn-rate logic:

- **Page:** more than 14.4x burn over both 5 minutes and 1 hour.
- **Ticket:** more than 6x burn over both 30 minutes and 6 hours.
- **Latency ticket:** successful-request p95 above 500 ms across short and
  comparison windows.

Alertmanager has no public receiver. Operators inspect alert state and
silences through the Grafana and Alertmanager services on the Tailscale-only
monitoring path. Configure any future notification integration inside the
tailnet or through an approved private relay; never add a public webhook
endpoint to the monitoring Compose overlay.
