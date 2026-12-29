<!-- docs-review: 2026-12-28 -->

# Migration inventory and dependency slices

This inventory is the working map for [#165](https://github.com/JeffLabonte/open-car-fleet/issues/165).
It records the current Django surface, proposed ownership, prerequisites, and
rollback seam for each migration slice. Paths are intentionally explicit so
future issues can update this page when a slice moves.

## Current inventory

| Area | Current implementation | Target owner | Migration seam |
| --- | --- | --- | --- |
| Authentication | `src/shop/auth.py`, `src/shop/middleware.py`, `src/shop/views/auth.py` | API auth adapter plus React auth state | Keep Hanko callback/session bridge and Django login route until API/browser parity passes |
| Fleet and membership | `src/shop/models/fleet.py`, `src/shop/views/fleet.py`, `src/shop/forms/fleet.py` | Shared fleet services, FastAPI, React | Feature flag/API route beside existing fleet URLs |
| Cars and parts | `src/shop/models/car.py`, `src/shop/views/car.py`, car forms/templates | Shared car services, FastAPI, React | UUID-based API resources beside Django detail/edit routes |
| Work jobs and reports | `src/shop/models/job.py`, `src/shop/models/report.py`, job/report forms/views | Shared maintenance services, FastAPI, React | Preserve assignment constraints and form behaviour in service tests |
| Inspections | `src/shop/models/inspection.py`, `inspection_point.py`, inspection views/templates | Shared inspection services, FastAPI, React | Keep wizard/autosave/history pages until browser parity and recovery checks pass |
| Attachments and documents | `src/shop/models/attachment.py`, `src/shop/views/attachments.py`, `src/car_docs/` | API upload/download policy plus media adapter | Keep `/attachments/...` permission-checked serving and `car_docs` routes during cutover |
| Imports and exports | `src/shop/importers.py`, `src/shop/exporters.py`, management commands and web views | Worker jobs with API initiation/status | Commands remain compatibility adapters; job records provide retry/status seam |
| Invitations and email | `FleetInvitation`, `src/shop/models/fleet.py`, MailerSend integration | Shared invitation service plus worker notification job | Preserve expiry, role, deduplication, and email failure semantics |
| Health and metrics | `src/shop/views/health.py`, `src/shop/metrics.py`, monitoring Compose overlay | Each service plus tailnet-only monitoring | Keep metric names and bounded labels stable across implementation changes; cutover gates emit private rollback metrics |
| Backups and restore | `scripts/backup-*.sh`, `restore_db`, Ansible backup role | Deployment/operations ownership | Existing snapshots and restore command remain authoritative |

## HTTP surface inventory

The current route groups are:

- Public/auth: `/login/`, `/auth/hanko/callback/`, `/logout/`, `/profile/`,
  `/welcome/`, `/theme/`, and the DEBUG-only test-session helper.
- Fleet: `/fleets/`, membership, sharing, invitations, import, and export.
- Vehicles: `/cars/`, parts, work jobs, reports, inspections, and history.
- Shops: `/shops/` and proof attachments.
- Documents and media: `/cars/<uuid>/docs/` and `/attachments/`.
- Operational: `/health/live/`, `/health/ready/`, and private `/metrics`.
- Localization and UX telemetry: `/i18n/setlang/` and CSRF-protected
  `/ux/events/`.

The API should introduce versioned resources without changing the existing
routes until a feature slice has passed its cutover gates. Redirects must
remain same-origin relative paths; untrusted redirect URLs must never be
assigned directly to `window.location`.

## Runtime and deployment inventory

| Concern | Current files | Target change |
| --- | --- | --- |
| Local services | `docker-compose.yml`, `Makefile`, `Dockerfile` | Add API/web/worker services while retaining a documented one-command local path |
| Production services | `docker-compose.prod.yml`, `ansible/roles/deploy/` | Add services with health checks, resource limits, logging, persistent media, and dependency ordering |
| Environment and secrets | `src/.env.template`, `ansible/roles/env/`, Vault-backed production env | Keep secrets out of images and arguments; add only service-specific variables |
| Database/cache | Compose `db` and `cache` services | Keep one PostgreSQL and Redis ownership model during migration |
| Observability | `docker-compose.monitoring.yml`, `monitoring/`, `src/shop/metrics.py` | Extend service labels and dashboards without public metrics exposure |
| Backups/rollback | `ansible/roles/backup/`, `scripts/restore-from-snapshot.sh`, deployment ledger | Verify all services are version-compatible before traffic changes |

## Dependency order

1. **#165 architecture inventory** — this document and boundary map.
2. **#166 ADR ratification** — confirm the target and migration gates.
3. **#167 shared application services** — extract invariants before API/worker
   duplication.
4. **#168 FastAPI contracts** and **#169 React shell** — establish parallel
   runtime seams.
5. **#170–#172 feature slices** — migrate user workflows.
6. **#173 worker** — move durable background work behind job contracts.
7. **#174–#176 operations and test expansion** — make the full stack deployable
   and verifiable.
8. **#177 cutover** then **#178 documentation** — retire Django only after the
   rollback window and operational evidence are complete.

## Rollback seams

- **Route seam:** keep the Django route active while the API/React route is
  behind a feature flag or controlled routing rule.
- **Data seam:** preserve the existing schema and write-compatible service
  behaviour; do not introduce irreversible schema changes in a feature slice.
- **Media seam:** keep the existing media paths and permission-checked serving
  endpoint until API downloads are verified.
- **Job seam:** allow a job to remain queued or be replayed by the compatibility
  management command; record idempotency keys before enabling retries.
- **Deployment seam:** retain the previous image, deployment ledger entry,
  smoke checks, and rollback verification procedure.

## Cutover status

Issue #177 adds a checked-in shadow route, a React promotion route, and a
Django rollback route in the web image. The Django service, templates, static
assets, authentication bridge, media serving, and dependencies remain
intentional rollback components. Promotion requires the evidence and
deprecation-window review in [the cutover runbook](../operations/cutover.md);
this issue does not retire them.

## Explicit open decisions for the next issues

- API browser authentication bridge: session cookie versus short-lived token
  exchange, including CSRF and same-origin requirements.
- Durable job backend and schema: Redis-backed queue versus PostgreSQL-backed
  job records, including operator visibility and retry ownership.
- React delivery mode: static assets served by the existing web container versus
  a separate web service in production.
- API versioning and error envelope: initial `/api/v1/` contract and backwards
  compatibility policy.

These decisions belong to #166–#169 and must be recorded before production
traffic is routed to the new services.
