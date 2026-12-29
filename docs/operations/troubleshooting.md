<!-- docs-review: 2026-12-29 -->

# Troubleshooting

Keep monitoring and diagnostics on the Tailscale path. Do not publish service
ports, `/metrics`, Grafana, Prometheus, Loki, Alertmanager, or log output to
the public internet.

## Local stack

```bash
make compose-config
docker compose ps
docker compose logs --tail=200 api django web worker db cache
```

If a service is unhealthy, check its dependency first. API and Django require
PostgreSQL and Redis; web requires both application services; worker requires
PostgreSQL and Redis. Check `GET /health/live` for process liveness and
`GET /health/ready` for dependency readiness.

Common fixes:

- **Database not ready:** run `docker compose logs db`; check the generated
  environment values and port conflicts; use `make db-reset` only when local
  data may be destroyed.
- **API or Django cannot connect:** confirm `POSTGRES_HOST=db` and that Redis
  is healthy; do not use production env files for local development.
- **Web returns a route mismatch:** check `WEB_CUTOVER_MODE` and
  `WEB_NGINX_CONFIG`; the supported pairs are `shadow`/`nginx.conf`,
  `react`/`nginx.conf.react`, and `django`/`nginx.conf.rollback`.
- **Worker is unhealthy:** inspect `docker compose logs worker`, run
  `docker compose exec worker python manage.py healthcheck_worker`, then
  inspect queued/failed jobs with `worker --list`. Stop and restart only after
  checking whether the job is safe to retry.
- **React changes are stale:** rebuild the web image or run `npm run web:build`;
  `web/dist/` is generated and must not be committed.

## Production incident triage

1. Confirm the alert and time window in the private dashboards.
2. Check `docker compose ... ps`, readiness, worker heartbeat, backup freshness,
   and recent deployment ledger events.
3. Run `scripts/post-deploy-smoke.sh` from a tailnet-connected host.
4. Preserve request IDs and timestamps, but redact tokens, cookies, emails,
   VINs, and request bodies.
5. If user impact or parity is worsening, follow the
   [cutover rollback runbook](cutover.md) before attempting data recovery.

For a database/media incident, use the [backup and restore runbook](backup-restore.md).
For a migration mismatch, use [migration and schema operations](../architecture/migrations.md).
