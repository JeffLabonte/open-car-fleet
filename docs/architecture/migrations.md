<!-- docs-review: 2026-12-29 -->

# Migration and schema operations

PostgreSQL is the system of record. Deployment orchestration runs Django
migrations before traffic is promoted; API, Django, and worker images must be
compatible with the resulting schema.

## Development

```bash
make check-migrations
poetry run python src/manage.py makemigrations --check --no-input
poetry run python src/manage.py showmigrations shop car_docs
```

When models change, create and review migrations locally, run the focused
tests, and include the migration in the same change. Data migrations that use
`ContentType` must use `get_or_create`, because post-migrate rows do not exist
until all migrations finish.

## Deployment policy

- Prefer additive columns, tables, and nullable/defaulted fields.
- Deploy code that can read both the old and new shape, migrate, then enable
  new writes or routes.
- Never make an irreversible schema change in a release that may be rolled
  back to the previous image.
- Take database and media safety snapshots before replacing a running release.
- Keep Django available until the staged cutover deprecation window closes.

Ansible waits for database readiness, runs migrations through the Django image,
then checks all service health checks. A migration failure is a failed deploy:
do not force traffic or delete volumes. Inspect the migration error, restore
the previous compatible application release, or follow the coordinated
[restore procedure](../operations/backup-restore.md).

## Recovery

Restoring a snapshot may require migration-history reconciliation for known
legacy snapshots. Only the documented restore script performs that
reconciliation. Verify migration state, representative records, attachments,
login, readiness, and worker processing before closing the incident.
