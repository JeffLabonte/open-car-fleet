<!-- docs-review: 2026-12-29 -->

# ADR 0002: Durable database-backed worker jobs

## Decision

Use a Django model in Postgres as the source of truth for asynchronous work.
Workers claim rows transactionally, record attempts and heartbeats, retry with
bounded exponential backoff, and leave terminal results and errors for
operators. Redis remains the cache/rate-limit service; it is not the durable
queue.

This keeps deployment rollback safe and avoids losing work when a container is
restarted. `select_for_update(skip_locked=True)` permits multiple workers
without duplicate claims. The existing request paths and maintenance cron are
retained until parity is demonstrated.

See the [worker contract](../specifications/worker-api-contract.md).
