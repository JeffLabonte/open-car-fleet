<!-- docs-review: 2026-12-29 -->

# ADR 0003: Staged, reversible web cutover

- **Status:** Accepted
- **Date:** 2026-12-29
- **Decision owners:** Open Car Fleet maintainers

## Decision

Traffic moves through three explicitly recorded states:

1. **Shadow:** the React bundle and FastAPI API serve the browser surface while
   Django continues to own authentication, media, operational endpoints, and
   every legacy route. This is the default.
2. **React:** after the evidence gates pass, nginx selects the React route
   configuration. Django remains deployed and database/media-compatible.
3. **Django rollback:** selecting `nginx.conf.rollback` sends application pages
   back to Django without changing persistent volumes, schema, auth, or media.
   `/api/` remains FastAPI in all three states.

The web image contains all three checked-in nginx configurations. A deployment
selects one with `WEB_NGINX_CONFIG`; changing the route owner is therefore an
auditable, reversible release change rather than an ad hoc container edit.

## Non-negotiable seams

- Hanko callback/session validation, CSRF, authorization, localization,
  permission-checked attachments, and media paths remain available in Django.
- PostgreSQL, Redis, worker, backups, restore, deployment ledger, and private
  monitoring are unchanged during the route switch.
- No Django templates, static assets, dependencies, or request-serving code are
  deleted by this cutover. Retirement is a separate change after the rollback
  window and evidence review.

See [cutover gates and rollback](../operations/cutover.md) for the operator
runbook and evidence format.
