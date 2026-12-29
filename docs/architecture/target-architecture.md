<!-- docs-review: 2026-12-28 -->

# Target architecture and service boundaries

This document defines the incremental target for issue [#165](https://github.com/JeffLabonte/open-car-fleet/issues/165).
It complements [ADR 0001](../adr/0001-react-fastapi-worker-modularization.md) and
the [API contract index](../specifications/api-contracts.md) with
the current ownership boundaries, deployment topology, migration seams, and
decisions that must remain stable while feature slices move.

## Current operating model

Open Car Fleet is currently a Django monolith:

- `shop` owns fleets, cars, maintenance, inspections, reports, known shops,
  users, invitations, attachments, imports, exports, and authentication.
- `car_docs` owns car-document views and models while reusing `shop` access
  helpers and middleware.
- PostgreSQL is the production database; SQLite is used for local tests.
- Redis backs rate limiting and cache behaviour.
- Media is persistent storage managed by the production Compose/Ansible stack.
- Hanko is the external identity provider; Django bridges its session token.
- Ansible deploys Docker Compose and runs migrations, backups, smoke checks,
  rollback checks, and monitoring services.

The current web boundary is the Django request process. Templates and static
JavaScript are served by Django, while management commands run operational and
batch work in a separate process when invoked.

## Target ownership boundaries

```mermaid
flowchart LR
    Browser[React web application] -->|same-origin HTTPS API| API[FastAPI API]
    Browser -->|static assets| Web[Web delivery service]
    API -->|shared application services| Domain[Framework-independent domain services]
    Worker[Worker and scheduler] -->|shared application services| Domain
    Domain --> DB[(PostgreSQL)]
    Domain --> Cache[(Redis)]
    Domain --> Media[(Persistent media)]
    API --> Hanko[Hanko identity provider]
    Worker --> Mail[MailerSend]
    Web -. transitional fallback .-> Django[Django web surface]
    Django --> Domain
    Monitoring[Prometheus / Grafana / Loki] -. tailnet only .-> API
    Monitoring -. tailnet only .-> Worker
    Monitoring -. tailnet only .-> Django
```

### React web application

Owns presentation, client-side routing, accessibility, localization, loading
states, error states, and user interaction. It does not access PostgreSQL,
Redis, media storage, or Hanko directly. Browser writes use the API's
documented CSRF/session or token bridge and same-origin policy.

### FastAPI API

Owns versioned HTTP contracts, request validation, authentication boundary,
authorization delegation, response serialization, upload/download mediation,
rate limiting, health/readiness, and API metrics. It must call shared
application services rather than duplicate Django form or view rules.

### Worker and scheduler

Owns durable asynchronous and scheduled work: staged attachment cleanup,
invitation expiry, imports, exports, notifications, and future long-running
scripts. Jobs must be idempotent, retryable, observable, bounded, and safe
during deploy and shutdown. The worker never trusts caller-supplied
authorization; jobs carry an explicit actor or system-purpose context.

### Shared application and domain services

Owns business operations and invariants independent of HTTP or templates:
user-scoped fleet access, fleet membership and invitations, car identity,
VIN validation, assignment mutual exclusion, inspections, reports, document
and attachment policy, imports, exports, and notification requests.

The first compatibility boundary is implemented in:

- `src/shop/services/authorization.py` for user-scoped querysets and access
  checks;
- `src/shop/services/domain.py` for transaction-wrapped car, work-job,
  report, inspection, and car-document operations;
- `src/shop/services/attachments.py` and
  `src/shop/services/invitations.py` for existing attachment and invitation
  workflows.

`src/shop/view_helpers.py` continues to expose the established helper names
as a compatibility adapter while Django views migrate to the service modules.

### PostgreSQL, Redis, and media

Remain shared infrastructure during the migration. PostgreSQL remains the
system of record. Redis remains the shared cache/rate-limit and future job
coordination store. Persistent media remains outside ephemeral containers and
is included in database/media backup and restore procedures.

### Authentication and identity

Hanko remains the identity provider. The API must validate the same identity
and preserve logout semantics. The browser bridge, cookie attributes, CSRF
policy, CORS policy, token refresh, and service-to-service authentication must
be specified and tested before enabling API writes.

## Non-goals

- No database rewrite or repository split.
- No change to Hanko, PostgreSQL, Redis, or media providers during the first
  migration phase.
- No removal of Django before parity, operational evidence, and rollback gates
  pass.
- No direct browser access to databases, Redis, media volumes, or provider
  credentials.
- No per-developer delivery metrics; service and system metrics remain the
  measurement boundary.

## Resolved boundary questions

| Question | Decision |
| --- | --- |
| Where is authoritative business logic? | Shared application/domain services, called by Django, FastAPI, and the worker. |
| Where is user authorization enforced? | Shared policy helpers/services, with an authenticated actor passed explicitly at every entry point. |
| Who owns file uploads? | API validation and permission mediation; media storage remains persistent infrastructure. |
| Who owns scheduled work? | Worker scheduler and durable job records; Django commands remain compatibility adapters during migration. |
| Who owns database migrations? | Deployment orchestration, before traffic is shifted; API and worker images must be compatible with the schema. |
| How is rollback performed? | Route/feature switch back to Django, deploy the previous compatible image, and restore data only through the existing documented restore process when required. |
| What remains public? | The user-facing web/API surface only. Monitoring endpoints and dashboards remain tailnet-only. |

## Migration gates

Every feature slice must provide:

1. A parity matrix for successful, unauthorized, invalid, and dependency-outage
   states.
2. Shared service tests proving data scoping and domain invariants.
3. API contract and browser tests before the React route becomes authoritative.
4. Metrics, logs, health checks, and rollback instructions.
5. A reversible route or feature switch with the Django path retained during
   the agreed rollback window.

The Django web surface is retired only after all slices meet the ADR's final
acceptance gates and a production-like rollback exercise succeeds.
