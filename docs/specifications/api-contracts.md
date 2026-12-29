<!-- docs-review: 2026-12-28 -->

# API contract index

This page is the contract anchor for the React/FastAPI migration described in
[ADR 0001](../adr/0001-react-fastapi-worker-modularization.md) and the
[target boundary](../architecture/target-architecture.md). It is deliberately
a planning artifact: no new API runtime is introduced by issue #165.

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

Each subsequent migration issue must add or update a versioned contract,
examples, negative cases, and contract tests before routing production traffic
to that resource.
