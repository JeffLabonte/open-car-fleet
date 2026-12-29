<!-- docs-review: 2026-12-29 -->

# Tailscale-only monitoring

Monitoring is an operator surface, not a public application surface. Grafana,
Prometheus, Alertmanager, Loki, exporters, and `/metrics` must be reachable
only through Tailscale HTTPS/MagicDNS or a private tailnet address.

## Rules

- Use `tag:monitoring` for monitoring hosts and `tag:admin` for authorized
  dashboard and alert operators.
- Use Tailscale Serve/MagicDNS with HTTPS; never use Tailscale Funnel.
- Do not publish monitoring ports on `0.0.0.0`.
- Use placeholders such as `https://<monitoring-tailnet-hostname>/` in public
  documentation and examples.
- Keep exporter files, logs, dashboards, and deployment evidence on the
  monitoring host and authorized tailnet storage.

Validate before deployment:

```bash
bash scripts/check-monitoring-exposure.sh
bash scripts/check-monitoring-exposure.sh --check-listeners --check-tailscale
```

Post-deploy smoke checks must run from a tailnet-connected operator host and
accept only HTTPS Tailscale or private addresses:

```bash
bash scripts/post-deploy-smoke.sh \
  --base-url https://<monitoring-tailnet-hostname>/
```

If a dashboard or metric endpoint is publicly reachable, treat it as a
security incident: remove the binding or proxy route, preserve the evidence,
rotate exposed credentials if applicable, and record the remediation.
