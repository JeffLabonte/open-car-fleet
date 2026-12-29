<!-- docs-review: 2026-12-28 -->

# API contract index

This page is the contract anchor for the React/FastAPI migration described in
[ADR 0001](../adr/0001-react-fastapi-worker-modularization.md) and the
[target boundary](../architecture/target-architecture.md). It is deliberately
The first runtime slice is implemented in `src/api/`; feature resources remain
incremental and must preserve the Django behaviour until cutover.

## Contract rules

- New resources use `/api/v1/` and a stable, machine-readable error envelope.
- Contracts describe authentication, authorization, validation, pagination,
  idempotency, rate limits, and observability labels.
- Responses contain no secrets, session tokens, raw provider errors, or
  unnecessary personal data.
- Resource access is scoped to the authenticated actor using the same policy
  rules as the Django surface.
- Breaking changes require a new version or an explicitly reviewed migration
  period.

## Planned contract groups

| Group | Initial resources | Source behaviour to preserve |
| --- | --- | --- |
| Identity | session, current user, logout | Hanko validation and session invalidation |
| Fleets | fleets, members, invitations | membership roles, invitation expiry, user scoping |
| Vehicles | cars, parts | UUID identity, VIN rules, fleet ownership |
| Maintenance | work jobs, reports, inspections | assignment exclusion and mechanic checks |
| Documents | car documents, attachments | content validation, ownership, safe download |
| Operations | health, job status, UX events | private metrics, CSRF/privacy, bounded labels |

## Initial runtime endpoints

- `GET /health/live` is public and only reports process liveness.
- `GET /health/ready` verifies database readiness and returns `503` on failure.
- `GET /api/v1/me` requires a validated Hanko bearer token or session cookie.
- `GET /api/v1/fleets` returns only the authenticated user's fleets.
- `GET /api/v1/fleets/{fleet_id}/cars` returns only cars in an accessible fleet.

Protected requests use the shared Redis-backed Django rate-limit cache and fail
closed when that protection is unavailable. CORS is disabled unless explicit
same-origin deployment origins are configured with `API_ALLOWED_ORIGINS`; the
API never enables wildcard origins with credentials.

Each subsequent migration issue must add or update a versioned contract,
examples, negative cases, and contract tests before routing production traffic
to that resource.
