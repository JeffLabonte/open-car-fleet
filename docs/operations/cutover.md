<!-- docs-review: 2026-12-29 -->

# Web cutover gates and rollback

This is the production runbook for issue #177. Monitoring and verification
URLs must be HTTPS endpoints on the Tailscale network; never expose dashboards,
metrics, or evidence endpoints publicly.

## States and route selection

| State | `WEB_CUTOVER_MODE` | `WEB_NGINX_CONFIG` | Browser pages | Auth/media/ops | API |
| --- | --- | --- | --- | --- | --- |
| Shadow (default) | `shadow` | `nginx.conf` | React | Django | FastAPI |
| React | `react` | `nginx.conf.react` | React | Django | FastAPI |
| Rollback | `django` | `nginx.conf.rollback` | Django | Django | FastAPI |

Deploying the rollback configuration does not reset volumes or run destructive
database operations. Keep the Django service, dependencies, templates, static
files, Hanko bridge, and media volume in every state.

## Required evidence gates

Record one JSON document for the release and run:

```json
{
  "parity": 0.999,
  "error_rate": 0.001,
  "p95_latency_ms": 400,
  "authz": true,
  "localization": true,
  "media": true,
  "backup": true,
  "rollback": true
}
```

```bash
python3 scripts/cutover-gate.py \
  --evidence cutover-evidence.json \
  --prometheus-output /var/lib/node_exporter/textfile_collector/open_car_fleet_cutover.prom
```

The release gate requires parity >= 99.5%, 5xx/error rate <= 1%, p95 <=
1500ms, and passing authorization, en-ca/fr-ca localization, media upload and
download, backup/restore verification, and rollback smoke evidence. Evidence
must be retained with the deployment ledger entry.

## Rollback triggers

Immediately select `WEB_CUTOVER_MODE=django` and
`WEB_NGINX_CONFIG=nginx.conf.rollback` when parity falls below 98%, error rate
exceeds 2%, authorization or media behavior regresses, or backup/rollback
evidence is missing. Also roll back on a failed private smoke check, unhealthy
API/Django/worker service, failed migration compatibility check, or a
user-impacting localization/authentication regression.

```bash
bash scripts/cutover-verify.sh \
  --base-url https://<tailnet-application-hostname>/ \
  --mode django \
  --evidence rollback-evidence.json
```

Then run `scripts/rollback-verify.sh` with the failed deployment ID and record
the incident and verification result in the deployment ledger. Do not use
`docker compose down -v`; restore data only through the documented snapshot
procedure when the release/schema are not compatible.

## Promotion checklist

1. Deploy shadow and run browser/API contract, authz, localization, attachment,
   backup/restore, and worker checks.
2. Verify the private `X-Open-Car-Fleet-Cutover` header and run
   `cutover-verify.sh --mode shadow`.
3. Review gate metrics and deployment ledger with an operator; promote using
   `nginx.conf.react`.
4. Observe the error-rate, latency, API, auth, media, worker, and backup
   dashboards for the rollback window. Keep Django running throughout.
5. Only after the documented deprecation window and a separate approval may
   Django templates/static request-serving code or dependencies be removed.
