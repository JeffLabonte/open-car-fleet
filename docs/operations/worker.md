<!-- docs-review: 2026-12-29 -->

# Worker service

The `worker` Compose service runs `python manage.py worker` and processes durable
`shop_worker_job` rows. Jobs are claimed transactionally, have a heartbeat and
are reclaimed after ten minutes without a heartbeat. Failures retry with
exponential backoff (up to five attempts by default) and then become `failed`.
Jobs should include an idempotency key when scheduled by an application flow.

Supported job kinds are `cleanup_staged_attachments`, `expire_invitations`,
`import_csv`, `export_fleet`, and `notification`. Payloads must contain only operator-approved
paths and identifiers. Fleet-scoped jobs must be created only after the caller
has passed the existing fleet authorization checks; the worker does not widen
those checks.

Operator examples:

```sh
python src/manage.py worker --list
python src/manage.py worker --enqueue cleanup_staged_attachments \
  --idempotency-key cleanup:hourly
python src/manage.py worker --once --max-jobs 20
python src/manage.py worker --retry-failed --once
```

SIGTERM stops the poll loop after the current bounded job. Compose gives the
worker a 30-second stop grace period. The existing request-path cleanup and
maintenance cron remain in place until worker parity is verified.

The durable record contract is documented in
[`docs/specifications/worker-api-contract.md`](../specifications/worker-api-contract.md)
and the design decision in
[`docs/adr/0002-durable-worker-jobs.md`](../adr/0002-durable-worker-jobs.md).

## Scheduling and safe operations

Production schedules the compatibility commands from the running application
image through Ansible. Keep the worker loop as the single consumer for
durable jobs; scheduled commands must enqueue an idempotent job rather than
performing unbounded work in cron. Record the schedule, expected cadence, and
operator owner with the deployment change.

When a worker is unhealthy, inspect the private worker dashboard and
`healthcheck_worker`, then review heartbeats and failed-job reasons. A job may
be retried only when its handler is idempotent and its payload still points to
an approved path and scope. During deployment, allow the 30-second graceful
stop period and verify that reclaimed jobs are not duplicated.

Worker metrics, logs, and job payloads are private. Do not include email
addresses, tokens, request bodies, or unrestricted filesystem paths in
observability data.
