<!-- docs-review: 2026-12-29 -->

# Backup and restore runbook

PostgreSQL and media are separate persistent stores and must be recovered
together from a compatible recovery point. The backup scripts run hourly
through Ansible and retain the ten most recent changed snapshots under
`/opt/backups/database` and `/opt/backups/media`.

## Verify backup health

From a Tailscale-connected operator host, inspect the private Grafana backup
dashboard or the node-exporter textfile metrics:

- `open_car_fleet_backup_success{backup="database|media"}`
- last-run and last-success timestamps;
- snapshot size;
- `open_car_fleet_restore_success`.

A successful no-change run still updates the success metric and retains the
latest snapshot. Investigate a missing or stale metric before relying on a
restore.

## Run an on-demand backup

```bash
make backup                 # database and media
make backup-database
make backup-media
```

These targets run through Ansible over Tailscale. Do not copy production
database dumps or media archives into the repository or public issue
attachments.

## Restore

Declare an incident, stop writes, identify matching database and media
snapshots, and record the operator and recovery point. From the application
host (or through an approved operator session) run:

```bash
sudo scripts/restore-from-snapshot.sh \
  --db-snapshot /opt/backups/database/snapshot-YYYYMMDD-HHMMSS.sql.gz \
  --media-snapshot /opt/backups/media/snapshot-YYYYMMDD-HHMMSS.tar.gz
```

The script stops the web service, creates pre-restore safety backups, resets
the PostgreSQL volume, restores the SQL dump, reconciles known migration
history edge cases, runs Django migrations, restores media ownership, and
starts the stack. It refuses to proceed when required inputs or safety
snapshots are unavailable. Never substitute `docker compose down -v` for this
runbook.

Afterward, verify `docker compose -f docker-compose.prod.yml ps`, migration
status, representative fleet/car/user/attachment counts, login, readiness,
media download, and worker health. Run the private
[post-deploy smoke checks](runbooks/post-deploy.md), record the restore metric,
and retain the pre-restore snapshots until the incident is closed.

## Compatibility

An application rollback is safe only when its migrations are compatible with
the current schema. If the schema itself must move backwards, restore a
coordinated data point and deploy the matching release; do not manually edit
production tables or migration history without an approved recovery plan.
