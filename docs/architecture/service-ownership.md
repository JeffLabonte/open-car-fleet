<!-- docs-review: 2026-12-29 -->

# Service ownership and contracts

The migration is a **shared-database, staged cutover**. The React shell,
FastAPI API, worker, and Django fallback are separate runtimes, but they share
the application/domain services, PostgreSQL, Redis, and persistent media.
Ownership is by responsibility, not by container.

| Service | Owns | Must not own |
| --- | --- | --- |
| React web shell | presentation, routing, accessibility, localization, loading/error states | credentials, database, Redis, media, Hanko calls |
| FastAPI API | `/api/v1` contracts, validation, auth boundary, authorization delegation, serialization, health and API metrics | duplicated business invariants or direct browser-to-database access |
| Worker/scheduler | durable jobs, retries, scheduled cleanup, imports, exports, notifications | request authorization decisions or unbounded work |
| Django fallback | login/callback/logout, legacy routes, templates, static/media compatibility, rollback traffic | new API-only contracts |
| Shared domain services | authorization, fleet scoping, VIN and assignment invariants, attachments, invitations, imports/exports | HTTP, template, or queue-specific policy |
| PostgreSQL | system-of-record data and migration history | public access |
| Redis | rate-limit and dashboard cache, future coordination | durable business records |
| Monitoring | private metrics, logs, dashboards, alerts | public endpoints or secrets |

The authoritative references are [ADR 0001](../adr/0001-react-fastapi-worker-modularization.md),
[ADR 0002](../adr/0002-durable-worker-jobs.md), [ADR 0003](../adr/0003-staged-web-cutover.md),
the [API contract index](../specifications/api-contracts.md), and the
[worker contract](../specifications/worker-api-contract.md).

## Change rules

1. Preserve the Django behaviour and shared invariants when adding an API or
   worker path.
2. Add a versioned contract, negative cases, authorization tests, and a
   rollback path before routing production traffic to a new resource.
3. Keep migrations backward-compatible with the previous release while both
   application versions may run.
4. Use stable, bounded metric labels; never put user data, tokens, VINs, or
   request bodies in logs or metrics.
5. Monitoring and deployment evidence are available only over Tailscale.

## Staged deprecation policy

The default route is `shadow`; promotion to `react` is an operator decision
after the [cutover gates](../operations/cutover.md) pass. Django remains
running through the complete rollback/deprecation window. Removal requires a
separate approval with parity, authorization, localization, media,
backup/restore, and rollback evidence. Do not delete templates, static assets,
authentication bridges, or Django dependencies merely because the React route
is serving traffic.
