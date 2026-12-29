<!-- docs-review: 2026-12-29 -->

# Worker job contract

`WorkerJob` rows have a `kind`, JSON `payload`, optional unique
`idempotency_key`, `available_at`, attempt limit, claim/heartbeat metadata,
terminal status, result, and bounded error text.

Applications enqueue through `shop.services.worker.enqueue_job` only after
performing normal authorization and tenant scoping. The worker never accepts
request users or broadens a fleet query. Handlers must be idempotent; file
imports and exports use operator-provided paths and fleet identifiers.

Current kinds: `cleanup_staged_attachments`, `expire_invitations`, `import_csv`,
`export_fleet`, and `notification`. New server scripts should register a
handler and add a focused test before scheduling it.
