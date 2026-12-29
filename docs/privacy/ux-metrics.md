<!-- docs-review: 2026-12-29 -->

# Privacy-safe UX metrics

The browser reports only bounded Web Vitals, device class, API time-to-first-call,
and HEART action names. Event payloads never include user identifiers, VINs, email
addresses, form values, tokens, URLs, exception text, or free text.

The event endpoint accepts only allow-listed fields and feeds Prometheus
histograms/counters. Grafana is available only through the private Tailscale
monitoring path; the browser endpoint does not expose a dashboard or query API.

Web Vitals are reviewed at p75 by mobile/desktop class. Product action rates are
always paired with server p95 latency and error-rate panels to avoid treating
activity volume as product success.
