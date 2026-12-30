<!-- docs-review: 2026-12-29 -->

# Deployment

Ansible-driven deployment for a single remote server over Tailscale.

## Prerequisites

Local machine:

- Python >= 3.12, Poetry, Docker (`make install-prereqs`)
- Ansible
- Tailscale client and tailnet access

Remote server:

- Ubuntu, Debian, Fedora, RHEL, or a RHEL derivative
- Passwordless `sudo` for the Ansible user

## 1. Connect to Tailscale

```bash
tailscale up
```

## 2. Configure inventory

```bash
scripts/setup-ansible-inventory.sh
```

This creates the gitignored `ansible/inventory.yml`. Edit it directly if needed:

```yaml
all:
  children:
    production:
      hosts:
        <tailnet-hostname>:
          ansible_user: deploy
          app_dir: /opt/open-car-fleet
          env_file: ./src/.env.production
```

The deployment preflight requires this file to contain at least one host in the
`production` group. `make check-tailscale` and `make ansible-deploy` fail before
connecting if the inventory is missing or has no production hosts. Direct
`ansible-playbook ansible/playbook.yml` runs also validate the production group
and fail instead of reporting a successful skipped deployment.

The configured `ansible_user` owns the application directory so the non-root
rsync connection can update it. The sync does not preserve controller-side file
ownership or group IDs.

> **SSH host-key verification:** Tailscale authenticates network membership, but it is not a substitute for SSH host-key verification. Ensure the deployment host's key is present in your `~/.ssh/known_hosts`, use an SSH CA, or pin fingerprints in the inventory. Do not disable `StrictHostKeyChecking`.

## 3. Prepare environment values

```bash
scripts/prepare-env.sh \
  --hanko-api-url https://your-hanko-api-url.hanko.io \
  --allowed-hosts "fleet.example.com" \
  --csrf-trusted-origins "https://fleet.example.com"
```

This writes `src/.env.production` with a generated Postgres password,
`DJANGO_TRUSTED_PROXY=True`, and blank application secret fields. Django trusts
the `X-Forwarded-Proto` header from Tailscale (or another reverse proxy).
During deploy, Ansible derives `src/.env.database` from this file on the
server, so the DB container receives only `POSTGRES_*` variables and stays in
sync with the web container.

Using a secure editor, set a strong `DJANGO_SECRET_KEY`,
`GRAFANA_ADMIN_PASSWORD`, and, when email delivery is enabled,
`MAILERSEND_API_TOKEN` in the generated env file. Set `GRAFANA_ROOT_URL` to the
HTTPS MagicDNS URL used for Grafana. The Ansible env role requires
`DJANGO_SECRET_KEY`, `GRAFANA_ADMIN_PASSWORD`, and `DEBUG=False`, uploads the
application env file with mode `0600`, and derives a separate monitoring env
file containing only the Grafana settings. Never commit production env files
or expose their values in command arguments or logs. See [Secrets
management](security/secrets-management.md) for the required values, rotation
procedure, and verification checklist.

## 4. Test connectivity

```bash
make ansible-ping
```

## 5. Deploy

```bash
make ansible-deploy
```

The playbook installs Docker, syncs the project source, uploads the env file, validates the Compose graph, takes safety snapshots when an existing release is running, builds the React delivery, FastAPI, transitional Django, and worker images, starts the production Compose stack, runs migrations through Django, waits for every service health check, fixes media ownership, and configures hourly backups. The application binding remains loopback-only; public HTTPS access is configured separately as described below. The default route state is the auditable shadow configuration. Promote only after the [cutover gates](operations/cutover.md) pass by selecting `WEB_CUTOVER_MODE=react` and `WEB_NGINX_CONFIG=nginx.conf.react`; rollback selects `WEB_CUTOVER_MODE=django` and `WEB_NGINX_CONFIG=nginx.conf.rollback`. Keep Django running in both states.

> **Database secrets:** `docker-compose.prod.yml` mounts a dedicated `src/.env.database` file into the Postgres container. Ansible generates this file on the server from `src/.env` during deploy, so it contains only `POSTGRES_*` variables and the password always matches the application containers.
>
> **Reverse proxy:** Production deploys are behind Tailscale HTTPS. `prepare-env.sh` sets `DJANGO_TRUSTED_PROXY=True` by default so Django trusts `X-Forwarded-Proto` and `SECURE_SSL_REDIRECT` does not create a redirect loop. If you disable the proxy, set `DJANGO_TRUSTED_PROXY=False` and `SECURE_SSL_REDIRECT=False`.

## Public frontend and Android telemetry

Telemetry uses the frontend's existing HTTPS URL and ports. A phone without
Tailscale can reach this application through **Tailscale Funnel**; the
frontend becomes public too, while Hanko and revocable device authentication
remain mandatory for protected data. Funnel exposes an entire listener, not
only a telemetry path. Never enable it on a listener hosting monitoring.

In the private deployment inventory, set:

```yaml
public_application: true
application_hostname: <application-tailnet-hostname>
application_url: https://<application-tailnet-hostname>/
```

Keep any Grafana/Prometheus/Alertmanager URLs on a separate private listener or
node. Inspect `tailscale serve status --json` before changing configuration.
The approved public listener has only `/` proxied to
`http://127.0.0.1:8000`. If it is not already configured, an authorized
operator can run `tailscale funnel --bg 8000` after confirming that no private
routes share port 443 and the tailnet permits Funnel. Do not reset an existing
Serve configuration or change the frontend ports. The deploy role checks this
topology with `scripts/check-application-funnel.py`.

Production Compose already includes FastAPI on the internal Docker network.
The web gateway forwards `/api/` to it; do not publish port 8001. API, Redis
and PostgreSQL stay internal; the gateway's published port remains loopback.
The gateway rejects public metrics/monitoring routes and restricts detailed
readiness to local health checks in all three cutover configurations.
Prometheus continues scraping Django's
internal `/metrics` directly. Do not expose monitoring via Funnel: the
monitoring-host `check-monitoring-exposure.sh --check-tailscale` remains
intentionally strict and should not be run against a public application node
as a substitute for checking its route isolation.

Deploy with the established Ansible/Vault environment and safety backups,
then verify through the actual trusted HTTPS URL:

For a legacy Django-only deployment, inspect the running database's
`SHOW data_directory` and Docker mounts before replacing infrastructure.
Some old containers have live data in an anonymous child volume even though
a named volume is mounted at its parent. Pin that existing data volume in
the server's protected root `.env` using `POSTGRES_DATA_VOLUME=<volume-name>`
and `POSTGRES_DATA_VOLUME_EXTERNAL=true`. Never assume the parent named
volume contains the database, or recreate PostgreSQL against an empty volume.
Keep the PostgreSQL major version unchanged.

When an existing monitoring installation is managed separately, do not start
another monitoring stack or generate replacement Grafana credentials. The
application-only rollout can build `docker-compose.prod.yml`, migrate through
a disposable Django container, and use `up -d --no-deps django api worker web`
to preserve the running database/cache and their volumes. Take database,
media, source and immutable image rollback snapshots first. Ansible's normal
combined stack remains the path for installations managed by its monitoring
overlay.

```bash
scripts/post-deploy-smoke.sh \
  --base-url https://<application-tailnet-hostname>/ \
  --public-application
```

This checks public login/static delivery, device-authentication JSON/401 and
rejection of monitoring routes. Do not use `curl -k` or disable certificate
verification. From a phone outside the tailnet, upload a disposable trip and
point batch using a newly issued token, retry them, and verify the trip UI;
then revoke the token. Keep the token out of shell arguments, URLs, logs and
screenshots. Configure it through the web profile/open-car-hud settings.

Disable telemetry access logs and preserve `Cache-Control: no-store` through
any additional proxy. No location/request bodies or device tokens should be
sent to analytics or logs. See the [telemetry contract](specifications/telemetry-api-contract.md)
for retention and map privacy. Roll back images/gateway configuration using
the existing release/snapshot procedure; the additive telemetry tables can
remain during an application rollback without modifying car mileage.

## Monitoring network and Tailscale access

The production Compose overlay
`docker-compose.monitoring.yml` adds an internal-only Docker network for
Grafana, Prometheus, Alertmanager, Loki, exporters, and the application's
metrics endpoint. Monitoring services must not publish ports on `0.0.0.0`;
they are reached through a Tailscale-connected proxy or Tailscale Serve using
MagicDNS.

Use placeholders when documenting or configuring tailnet names:

```text
https://<monitoring-tailnet-hostname>/
```

The approved access model is:

- `tag:monitoring` for the monitoring host and services.
- `tag:admin` for operators who may view or administer dashboards and alerts.
- Tailscale Serve/MagicDNS with HTTPS; never Tailscale Funnel for monitoring.
- Grafana, Prometheus, Alertmanager, Loki, exporters, and `/metrics` have no
  public host-port bindings.

Validate the Compose and host exposure before deployment:

```bash
bash scripts/check-monitoring-exposure.sh
bash scripts/check-monitoring-exposure.sh --check-listeners --check-tailscale
```

The overlay also includes private node-exporter, cAdvisor, and Redis exporter
services. Host exporters use the internal monitoring network only. Backup
scripts publish success, last-run, last-success, size, and restore-drill
metrics through the node-exporter textfile collector; exporter files and
container logs must remain restricted to the monitoring host and authorized
tailnet operators.

Ansible copies the non-secret `WEB_CUTOVER_MODE` and `WEB_NGINX_CONFIG` values
into `.env.monitoring` because Compose interpolation uses that file during a
production deploy. Keep those values aligned; the checked-in configurations
are the only supported route choices.

## Rate-limit cache and staged uploads

Production Compose runs a Redis cache shared by all Gunicorn workers and sets
`RATELIMIT_CACHE_URL=redis://cache:6379/0`. If you use an external Redis
service, update that value in `docker-compose.prod.yml`. With `DEBUG=False`,
Django refuses to start when `RATELIMIT_CACHE_URL` is missing; if Redis becomes
unavailable, rate-limited requests fail closed rather than bypassing limits.
The same Redis location backs the `dashboard` cache alias, which stores
user-and-fleet-scoped dashboard data for 60 seconds. Development and tests use
local-memory cache aliases instead.

Staged uploads are subject to a per-user size quota. On PostgreSQL, each
upload checks the user's unclaimed staged files and saves the new file in one
transaction while locking that user's row, so concurrent uploads by the same
user cannot both pass the quota check.

Ansible schedules `purge_staged_attachments` hourly through the running web
container. It removes unclaimed uploads after the 12-hour retention window;
upload requests do not scan or purge the global staged-file set.

## Media

Uploaded files live in a Docker named volume mounted at `/app/src/media`. During deploy, any existing `src/media/` directory on the host is archived into `/opt/backups/media` and copied into the container volume.

The production Compose graph keeps the `db`, `cache`, `api`, `django`, `web`,
and `worker` services on the application network. Database and Redis
readiness gates run before application processes; API, Django, web, and worker
health checks must pass before the Ansible deployment is considered complete.
All services use bounded JSON logging, while Django security events continue
to use the restricted host journald socket.

## Backups

Hourly cron jobs back up media and the Postgres database to `/opt/backups/{media,database}`. A new snapshot is created only when the content has changed (sha512 comparison). The 10 most recent snapshots are kept.

Run backups manually:

```bash
make backup          # both
make backup-media
make backup-database
```

Snapshot names:

- Media: `snapshot-YYYYMMDD-HHMMSS.tar.gz`
- Database: `snapshot-YYYYMMDD-HHMMSS.sql.gz`

## Rollback and restore

Deploys never remove PostgreSQL or media data. Before replacing an existing
release, Ansible creates database and media safety snapshots. A failed
verification leaves the persistent volumes intact; restore the last known-good
application release archive and run the Tailscale-only verification script:

```bash
sudo /opt/open-car-fleet/scripts/rollback-release.sh \
  --archive /var/lib/open-car-fleet/releases/previous-<timestamp>.tar.gz
sudo /opt/open-car-fleet/scripts/rollback-verify.sh \
  --base-url https://<monitoring-tailnet-hostname>/ \
  --rollback-of <deployment-id>
```

Release archives exclude environment files, database backups, and media. The
rollback script snapshots both persistent stores, stops only application
containers, rebuilds the selected release, and never uses `docker compose down
-v`. Roll back only to a release whose migrations are compatible with the
current schema; use the restore procedure below for a coordinated data
recovery.

Use `restore-from-snapshot.sh` only for data recovery. It refuses to reset
volumes until current database/media safety snapshots succeed, then restores
the selected snapshots and reapplies migrations. Keep both snapshots from the
same recovery point and verify Vault/secret access before restarting services.
See [the architecture decision](adr/0001-react-fastapi-worker-modularization.md)
and [the API contract index](specifications/api-contracts.md) for the
incremental cutover and compatibility boundaries.

See [ADR 0003](adr/0003-staged-web-cutover.md) and the
[cutover runbook](operations/cutover.md) for the evidence format, private
monitoring requirements, rollback triggers, and deprecation window. Django
templates, static assets, and request-serving dependencies are deliberately
retained until that window and its evidence review are complete.

The [service ownership guide](architecture/service-ownership.md) defines which
runtime owns each responsibility. The [migration runbook](architecture/migrations.md)
defines backward-compatible schema sequencing. Monitoring access is governed
by the [Tailscale-only monitoring rules](security/tailscale-monitoring.md).

## Registry-based deploys (future)

When you move to a registry workflow, update the `deploy` role to pull a prebuilt image instead of building on the server.
