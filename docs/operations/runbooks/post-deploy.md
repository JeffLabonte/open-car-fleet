<!-- docs-review: 2026-12-28 -->

# Post-deploy and rollback verification

Production Ansible deployments require `monitoring_url` to be an HTTPS
Tailscale URL. After the web container is ready, Ansible runs
`scripts/post-deploy-smoke.sh` against that URL and does not record a
successful deployment until the checks pass.

The smoke checks cover:

- liveness and dependency-aware readiness;
- the login entry point and a read-only root request;
- the private `/metrics` endpoint and a static asset;
- optional private Grafana, Prometheus, and Alertmanager readiness URLs.

Run the same checks manually from a tailnet-connected operator host:

```bash
bash scripts/post-deploy-smoke.sh \
  --base-url https://<monitoring-tailnet-hostname>/
```

For a rollback, verify the previous release and append a new immutable
rollback event:

```bash
bash scripts/rollback-verify.sh \
  --base-url https://<monitoring-tailnet-hostname>/ \
  --rollback-of <failed-deployment-id> \
  --release <rollback-release>
```

The rollback event uses `rollback_of`/`rollback_reference` to preserve the
failed deployment row and allows failed-deployment recovery time and rework
rate to be calculated without rewriting history.
