<!-- docs-review: 2026-12-28 -->

# API contract index

This page is the contract anchor for the React/FastAPI migration described in
[ADR 0001](../adr/0001-react-fastapi-worker-modularization.md) and the
[target boundary](../architecture/target-architecture.md). It is deliberately
versioned and additive. The first runtime slice is implemented in `src/api/`;
feature resources remain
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

Vehicle GPS/OBD ingestion and device authentication are specified in
[Vehicle telemetry API v1](https://github.com/JeffLabonte/open-car-fleet/blob/main/specifications/telemetry-api-contract.md).
This device-only surface is separate from the Hanko browser API below.

- `GET /health/live` is public and only reports process liveness.
- `GET /health/ready` verifies database readiness and returns `503` on failure.
- `GET /api/v1/me` requires a validated Hanko bearer token or session cookie.
- `PATCH /api/v1/me` reuses the Django profile form; `POST /api/v1/me/onboarding`
  reuses onboarding validation and preserves mechanic promotion semantics.
- Unsafe requests authenticated by the Hanko session cookie require the
  `csrftoken` cookie and matching `X-CSRFToken` header. Bearer-token requests
  remain suitable for non-browser clients.
- `GET /api/v1/fleets` returns only the authenticated user's fleets.
- `GET /api/v1/fleets/{fleet_id}/cars` returns only cars in an accessible fleet.
- Fleet members, invitations, invitation acceptance, and role updates are
  exposed under `/api/v1/fleets/...`; role assignment uses
  `FleetSharingPermissions`, and expired invitations return `410`.

The React shell continues to enter through Django's `/login/` and Hanko
callback, and logs out through Django's CSRF-protected `POST /logout/` route.
This keeps session rotation, Hanko revalidation, safe redirects, and the
legacy rollback surface in one authority while the API handles authenticated
domain reads and writes.

Protected requests use the shared Redis-backed Django rate-limit cache and fail
closed when that protection is unavailable. CORS is disabled unless explicit
same-origin deployment origins are configured with `API_ALLOWED_ORIGINS`; the
API never enables wildcard origins with credentials.

Each subsequent migration issue must add or update a versioned contract,
examples, negative cases, and contract tests before routing production traffic
to that resource.
