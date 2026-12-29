<!-- docs-review: 2026-12-28 -->

# ADR 0001: Modularize the application with React, FastAPI, and a worker

- **Status:** Accepted
- **Date:** 2026-11-30
- **Ratified:** 2026-12-29
- **Decision owners:** Open Car Fleet maintainers

## Context

Open Car Fleet is currently a Django 6 monolith. Django owns the domain model,
server-rendered templates, static JavaScript, Hanko authentication/session
bridging, file uploads, management commands, and the production web process.
The application must evolve toward a modular web application, API, and worker
without losing the existing fleet, vehicle, maintenance, inspection,
attachment, invitation, backup, and deployment behavior.

The current deployment is an Ansible-managed Docker Compose stack with
PostgreSQL, Redis, one Django/Gunicorn web service, persistent media, and
scheduled maintenance commands. The migration must preserve those operational
properties while allowing the UI, API, and background workloads to evolve
independently.

## Decision

Use an incremental strangler migration:

1. Keep the repository as a monorepo while the service boundaries and shared
   contracts are established.
2. Introduce a React web application for presentation and client-side
   navigation.
3. Introduce a FastAPI service for authenticated, authorized domain operations
   and versioned API contracts.
4. Introduce a worker service for scheduled and asynchronous work, including
   staged attachment cleanup, invitation expiry, imports, exports,
   notifications, and future server scripts.
5. Extract framework-independent application services and authorization
   policies before moving feature slices so the API and worker do not duplicate
   Django view/form behavior.
6. Migrate feature slices behind compatible routes or feature switches. Keep
   the Django request-serving surface available until each slice has parity,
   test coverage, operational evidence, and a documented rollback path.
7. Retain PostgreSQL, Redis, persistent media, Hanko identity, Ansible, and
   Docker Compose initially. Change the data schema only when a service
   boundary or durable job requirement requires it.
8. Retire Django templates and the Django web process only after the React/API
   application and worker pass the final cutover gates.

The API authentication design must preserve Hanko while explicitly defining the
browser session or token bridge, cookie and CSRF behavior, CORS policy, logout,
refresh, and service-to-service authentication before production cutover.

The implementation boundary and current-state inventory are maintained in
[Target architecture and service boundaries](../architecture/target-architecture.md)
and [Migration inventory and dependency slices](../architecture/migration-inventory.md).
The planned versioned interface is anchored by the
[API contract index](../specifications/api-contracts.md).

## Alternatives considered

### Keep Django templates and only add API endpoints

**Pros**

- Lowest immediate migration risk and operational change.
- Existing authentication, forms, templates, and tests remain usable.
- No second frontend toolchain is required.

**Cons**

- The UI remains tightly coupled to Django rendering and request lifecycles.
- API contracts are likely to mirror view implementation instead of domain
  boundaries.
- Background work and long-running scripts remain coupled to the web process.
- It does not provide the requested React application modularity.

### Keep Django as the API/backend and replace only the UI

**Pros**

- React can be introduced while reusing Django ORM, authentication, admin,
  permissions, and deployment.
- Lower backend migration effort than replacing the request layer.
- Django REST behavior could provide an intermediate API.

**Cons**

- Django remains the central runtime and limits the intended FastAPI boundary.
- A second framework/API layer can add complexity without removing the
  monolith.
- Worker and API responsibilities still need to be extracted later.

### Big-bang rewrite to React and FastAPI

**Pros**

- A clean target architecture from the first production release.
- No transitional route or compatibility layer.
- Potentially simpler final repository structure.

**Cons**

- Highest parity and data-integrity risk.
- Authentication, uploads, authorization, localization, and edge cases must
  all be recreated at once.
- Rollback is difficult after a data or session cutover.
- The migration would delay incremental user-visible value and feedback.

### A separate Node/BFF layer or another Python API framework

**Pros**

- A Node BFF could align closely with React and provide frontend-specific
  aggregation.
- Other Python frameworks may offer different ecosystem strengths.

**Cons**

- Adds another language/runtime and deployment surface.
- Duplicates business rules unless domain services are extracted first.
- Does not offer a clear benefit over FastAPI for this Python codebase.

## Rationale

The incremental React/FastAPI/worker design provides:

- independent UI, API, and background-work deployment and scaling;
- explicit, reusable API contracts for future clients;
- a smaller request-serving surface and clearer ownership boundaries;
- isolated retries and observability for long-running work;
- a rollback-capable migration rather than a single irreversible cutover;
- continued use of the existing database, identity provider, media, backups,
  and Ansible operating model during the transition.

The principal costs are temporary duplication, more services to operate,
authentication and browser security complexity, API versioning, additional CI
and observability work, and increased resource usage. These costs are accepted
because the requested modularity and long-term separation outweigh the
short-term migration overhead.

## Consequences

### Positive consequences

- React can evolve independently from backend rendering.
- FastAPI exposes an explicit OpenAPI contract and can serve non-browser
  clients.
- Worker jobs can be idempotent, retryable, observable, and isolated from
  request latency.
- Each feature slice can be tested and rolled back independently.
- Deployment can scale API, frontend, and worker processes separately.

### Negative consequences and risks

- The transition temporarily requires Django and the new services together.
- Browser authentication, CSRF, CORS, cookies/tokens, and logout behavior
  need dedicated design and tests.
- API schema and backwards compatibility become maintained interfaces.
- Data access and authorization must not drift between Django, FastAPI, and
  worker code.
- Ansible, Compose, CI, monitoring, backups, and incident procedures become
  multi-service concerns.
- A worker introduces duplicate execution, retry, and shutdown failure modes.

## Security and reliability requirements

- Preserve user-scoped fleet, car, document, attachment, and invitation
  authorization in every API and worker entry point.
- Keep Hanko as the identity provider and document the server-side session or
  token validation boundary.
- Define same-origin/CORS and CSRF rules before enabling browser writes.
- Preserve upload extension, declared content-type, magic-byte, size, count,
  quota, and permission checks.
- Keep production rate limiting shared through Redis and fail closed.
- Make worker jobs idempotent, observable, retryable, and safe across deploys.
- Keep secrets out of images, source synchronization, command arguments, and
  logs; retain the existing Ansible/Vault production requirements.
- Preserve database and media backup/restore procedures and test them against
  the new service stack.

## Migration and acceptance gates

The Django web surface may be retired only when all of the following are true:

1. React/API feature parity is demonstrated for every supported workflow.
2. API contract, authorization, upload, and error behavior tests pass.
3. Browser E2E tests cover login, fleet sharing, maintenance, inspections,
   attachments, documents, imports, exports, and failure states.
4. Worker jobs have retry, idempotency, observability, and deploy-safety tests.
5. Ansible deployment, health checks, migrations, backups, restore, and
   rollback have been exercised on a production-like environment.
6. Performance, error-rate, accessibility, localization, and security checks
   meet agreed thresholds.
7. A rollback release remains deployable and the deprecation window has been
   communicated.

## Revisit conditions

Revisit this ADR if service ownership changes, the application moves away from
Docker Compose/Ansible, Hanko is replaced, PostgreSQL/media are externalized,
or the operational cost of the multi-service design exceeds its modularity
benefits.

## Ratification record

The maintainers accepted this ADR after the architecture inventory was
documented. Acceptance confirms the incremental strangler strategy and its
rejected alternatives; it does not authorise production traffic migration.
Each implementation issue must still satisfy the migration gates above and
record any material boundary change in a follow-up ADR or amendment.
