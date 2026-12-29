# Codebase Audit & Metrics / Tailscale Monitoring Implementation Plan

**Repository:** `JeffLabonte/open-car-fleet`
**Audit date:** 2026-12-28
**Scope:** Static repository audit only. No application code, deployment configuration, or dependency manifests were changed for this audit.

## Executive summary

The repository has useful delivery-quality checks, security event logging, database/cache health checks, backups, and Tailscale-aware deployment procedures. It does **not** currently have an operational metrics pipeline, an application health/metrics endpoint, a deployment ledger, automated production deployment telemetry, field Web Vitals, API consumer telemetry, or a monitoring/alerting UI.

The highest-risk gap is architectural: the production web service is published as `8000:8000` and Gunicorn binds `0.0.0.0:8000`. The repository documents Tailscale HTTPS as the intended production access path, but does not enforce that path or provide a checked-in Tailscale Serve, ACL, firewall, or monitoring configuration. Future metrics endpoints, dashboards, and alerting UIs must be private to the tailnet; no new monitoring service should publish a public host port.

The recommended approach is incremental:

1. **Phase 1:** establish a balanced 12-metric baseline, private liveness/readiness and metrics access, structured request telemetry, deployment records, and burn-rate alerts.
2. **Phase 2:** add DORA analytics, Web Vitals/API/HEART instrumentation, code-health and AppSec trend dashboards, FinOps/resource telemetry, and richer incident workflows.
3. **Phase 3:** harden operations with automated rollback evidence, SLO error budgets, recurrence analysis, capacity forecasting, and continuous tailnet exposure tests.

Metrics must be scoped to services, environments, routes, release versions, and tenants/features where appropriate. They must not rank individual developers or expose PII.

## Evidence boundaries and worktree status

The worktree was already dirty before this report. Existing modified and untracked files were left untouched. In particular, this report does not interpret unrelated working-tree changes as part of the requested implementation. The audit is based on repository structure, tracked configuration, and the existing deployment/application patterns.

The ignored local `ansible/inventory.yml` was identified as an operational risk during the audit. The report intentionally does not reproduce any credential or secret value.

## Existing instrumentation and operational inventory

| Area | Existing capability | Evidence | Assessment |
|---|---|---|---|
| CI quality | Lint/format checks, unit tests, coverage, mutation testing, browser E2E | `.github/workflows/test.yml:1-17,43-154` | Good quality gate; no production telemetry |
| Dependency integrity | Poetry lockfile hash/wheel checks | `src/shop/tests/test_ci_dependency_security.py:1-18`, `docs/development.md:26-30` | Strong registry-integrity guard; not a complete SCA program |
| Dependency updates | Dependabot for Python and GitHub Actions | `.github/dependabot.yml:1-28` | npm coverage is absent |
| Authentication/security events | Dedicated `security` logger for auth, denial, and rate-limit events | `src/settings/settings.py:348-384` | Useful audit trail, not alerting or request observability |
| Log retention | Production syslog/journald routing and persistent journal policy | `docker-compose.prod.yml:49-51`, `ansible/roles/deploy/tasks/main.yml:2-33` | Retention exists; structured correlation and central querying do not |
| Database/cache health | Compose health checks for PostgreSQL and Redis | `docker-compose.prod.yml:10-24` | Dependency checks only; no web readiness or exported metrics |
| Product metrics | Fleet and inspection counts rendered in product views | `src/shop/views/fleet.py:31-32,98-107`, `src/shop/views/inspection.py:234-239` | Business UI metrics, not service telemetry |
| Deployment | Manual Ansible deployment over Tailscale/SSH | `ansible/roles/app/tasks/main.yml:1-30`, `ansible/roles/deploy/tasks/main.yml:35-58` | No deployment ledger, outcome model, or automated DORA calculations |
| Backup | Scheduled database/media backups and retention guidance | `docs/deployment.md:113-120`, `scripts/backup-database.sh`, `scripts/backup-media.sh` | No backup freshness/size/success monitoring |
| Tailscale | Preflight checks and Tailscale-oriented inventory/deployment documentation | `scripts/check-tailscale.sh:17-28,57-59`, `scripts/setup-ansible-inventory.sh:30-55`, `docs/deployment.md:3,18-21,37,83-85` | Operator access support only; no monitoring access policy |
| Browser testing | Responsive Selenium coverage including phone viewport checks | `tests/e2e/test_browser.py:55-129` | No RUM, Web Vitals, client errors, or lab budgets |
| Runtime limits | No production CPU/memory limits or container resource telemetry | `docker-compose.prod.yml:1-63` | Capacity and unit-cost data unavailable |

## Findings by severity

### Critical

No repository finding is classified as Critical based solely on checked-in code. The lack of monitoring is serious, but it is a visibility and operational maturity gap rather than evidence of a currently exploitable monitoring endpoint.

### High

#### H-01 — Production ingress is not demonstrably Tailscale-only

`Dockerfile:68-70` starts Gunicorn on `0.0.0.0:8000`, and `docker-compose.prod.yml:30-53` publishes `8000:8000` without a host-IP restriction. The intended Tailscale HTTPS path is documented in `docs/deployment.md:83-85`, but no repository-enforced reverse proxy, `tailscale serve` rule, host firewall rule, or continuous exposure test proves that public internet traffic cannot reach the application.

Development Compose also publishes web, PostgreSQL, and Redis ports (`docker-compose.yml:2-13,19-29,34-54`), and the Makefile defaults the development server to `0.0.0.0` (`Makefile:11-12,105-106`). This conflicts with the README's loopback-oriented development guidance (`README.md:35`).

**Impact:** Any future `/metrics` endpoint or monitoring UI could accidentally become public, and the current application exposure cannot be inferred safely from Compose alone.

**Required direction:** Bind operator-facing services to loopback or the Tailscale interface, use Tailscale Serve/MagicDNS or a private container network behind a Tailscale-only proxy, remove public monitoring ports, and add an automated `ss`/Compose/config/external-probe check.

#### H-02 — The local ignored Ansible inventory contains unsafe SSH settings

The local ignored `ansible/inventory.yml` contains a host-key bypass and a stored become credential according to the audit evidence. This is a worktree operational finding, not a tracked-file secret disclosure. It conflicts with the host-key verification guidance in `docs/deployment.md:43`.

**Impact:** Deployment trust can be weakened and credentials may be exposed through local file handling.

**Required direction:** Remove `StrictHostKeyChecking=no`, pin or verify host keys, enforce owner-only permissions, rotate any credential that escaped its intended scope, and add a safe-inventory validation task without printing secret values.

### Medium

#### M-01 — No application liveness, readiness, or metrics endpoint

`src/settings/urls.py:23-32` has no health or metrics route. Production Compose checks PostgreSQL and Redis but not the web container (`docker-compose.prod.yml:10-24,30-53`). Deployment ends at `docker compose ps` rather than an HTTP readiness or post-deploy smoke check (`ansible/roles/deploy/tasks/main.yml:35-58,89-93`).

#### M-02 — No RED/Four Golden Signals or USE telemetry

There is no Prometheus/OpenTelemetry integration, request counter, duration histogram, status-class counter, saturation metric, database pool metric, cache metric, or host/container exporter. The product's `dashboard_metrics` are domain counts, not operational metrics.

#### M-03 — Latency, error semantics, and SLOs are undefined

No histogram buckets or p50/p95/p99 recording exists. Explicit errors (5xx/exceptions), implicit errors (successful HTTP responses with invalid payloads), and policy/SLO violations are not separately classified. No 99.9% availability budget, multi-window burn-rate alert, MTTD, MTTR, or incident recurrence calculation is configured.

#### M-04 — Logs lack request correlation and an operational query path

Security events are routed to production syslog and journald, but there is no structured request log schema, request/correlation ID propagation, redaction contract for application logs, central log query UI, or alert integration. `docs/security/audit-logging.md:18-39` documents useful events but also notes discarded syslog sink errors.

#### M-05 — Delivery is manual and not measured as production delivery

`.github/workflows/test.yml:1-17,43-154` is a CI validation workflow and has no production deployment job. The Ansible deployment path (`ansible/roles/app/tasks/main.yml:1-30`) synchronizes/builds on the server and has no durable ledger for `planned`, `hotfix`, `rollback`, or `incident_id`.

Consequently, first commit-to-live change lead time, deployment frequency, failed deployment recovery time, change failure rate, and deployment rework rate cannot be computed reliably. CI retries, staging/no-op reconciliations, and production releases are not explicitly separated.

#### M-06 — AppSec automation is incomplete

CI lacks visible SAST, SCA/CVE, secret scanning, and container-image scanning. Dependabot covers Python and GitHub Actions but not npm (`.github/dependabot.yml:1-28`). The lockfile integrity test is valuable but does not identify vulnerable packages or escaped secrets.

#### M-07 — Resource, backup, and unit-economics telemetry is absent

`docker-compose.prod.yml:1-63` specifies no CPU/memory limits or exporters. Backup schedules and retention are documented, but backup success, age, size, disk headroom, and restore drill status are not monitored. External email/Google Drive calls are not visibly tagged or logged by feature/tenant, so cost per active user/request cannot be computed.

#### M-08 — Complexity/churn, flaky-test rate, and CI duration are not tracked

The repository runs mutation tests and coverage, but no trend data links complexity to git churn, tracks flaky test rate against a quarantine threshold, records CI duration by job, or detects short-term code churn and duplicated blocks. Coverage is present but should remain a floor rather than the headline health metric.

### Low

#### L-01 — No field or lab Web Vitals

`tests/e2e/test_browser.py:55-129` validates browser layouts and flows, but no `web-vitals` RUM, mobile/desktop segmentation, Lighthouse CI, or bundle-size budget captures LCP, INP, CLS, TTFB, or FCP.

#### L-02 — No API consumer, TTFC, or HEART telemetry

No instrumentation was found for time to first call, unique API consumers, rolling 28-day usage, 4xx versus 5xx API errors, task success, adoption, or retention. Any future product analytics must be privacy-minimized and must not capture PII.

#### L-03 — No continuous tailnet exposure regression test

`scripts/check-tailscale.sh` validates local Tailscale state and SSH reachability, but it does not inspect listening sockets, firewall rules, Compose host bindings, Tailscale Serve configuration, ACL tags, or public reachability of monitoring surfaces.

## Target measurement architecture

### Service and event dimensions

Use bounded, non-PII labels: `service`, `environment`, `route_template`, `method`, `status_class`, `outcome`, `release`, `region` (if introduced), and `tenant_class`/`feature` only where required for unit economics. Never label by raw URL, email, VIN, user ID, commit author, or arbitrary exception text.

The deployment ledger should preserve immutable original deployment rows. A rollback is a new event referencing the failed deployment; it must not overwrite the original outcome. Required fields are:

`deployment_id`, `service`, `environment`, `release`, `commit_sha`, `first_commit_at`, `planned`, `hotfix`, `rollback`, `incident_id`, `started_at`, `live_at`, `completed_at`, `outcome`, `failure_class`, `rollback_of`, and `verification_result`.

### Phase 1 balanced baseline: 12 metric families

These are the minimal balanced baseline before advanced dashboards:

1. Request rate by service/route template.
2. Successful-request duration histogram with p50/p95/p99.
3. Failed-request duration histogram with p50/p95/p99.
4. Explicit error rate: HTTP 5xx plus uncaught exceptions.
5. Client/policy rejection rate: HTTP 4xx and rate-limit denials.
6. Implicit invalid-response rate from explicit application invariants.
7. Liveness/readiness availability and dependency readiness.
8. Host/container CPU utilisation and saturation.
9. Host/container memory utilisation and saturation.
10. Disk/media/backup storage headroom and backup freshness.
11. Database/cache health and operation error rate.
12. Deployment frequency plus CFR/rework/recovery fields from the deployment ledger.

The first dashboard should show these as service-level trends and SLO/error-budget views, not individual performance rankings. Advanced DORA, RUM, AppSec, FinOps, and HEART panels follow only after the baseline is trustworthy.

### SLO and alerting policy

Start with availability and successful-request latency SLOs. For a 99.9% 30-day availability objective, the error budget is approximately 43.2 minutes. Use multi-window, multi-burn-rate alerts, for example:

- page: approximately 14.4x over 5 minutes and 1 hour;
- ticket: approximately 6x over 30 minutes and 6 hours;
- ticket/investigate: approximately 1x over 3 days.

Tune windows and burn factors after observing traffic volume. Do not page on a single static latency or error spike. Failed-request latency must be visible separately so retries or fast failures cannot make successful traffic appear healthy.

### Tailscale-only reference architecture

1. Prometheus, Grafana, Alertmanager, Loki, exporters, and any custom metrics endpoint run on an internal Docker network with no public host port.
2. A Tailscale-connected proxy or `tailscale serve` exposes only the required HTTPS names on the tailnet.
3. If a host binding is unavoidable, bind to the host's Tailscale IP or loopback only; never use `0.0.0.0` for monitoring services.
4. Use MagicDNS and HTTPS certificates through Tailscale Serve. Do not use Funnel for monitoring.
5. Apply ACL tags such as `tag:monitoring` and `tag:admin`; allow only approved operator groups to reach monitoring ports.
6. Add a CI/deployment check that rejects public host bindings for monitoring and verifies the listening address with `ss -lntp`.
7. Keep application business authentication and tailnet access separate: tailnet membership is network access, while Grafana/Alertmanager authentication and least privilege remain required.

## Phased implementation roadmap (`TASKS`)

### Phase 1 — Private balanced baseline

#### M-01: Establish tailnet-only monitoring network and exposure guard

- **Layer:** `Tailscale Infra`
- **Priority:** `Critical`
- **Files to Create/Modify:** `docker-compose.monitoring.yml`, `docker-compose.prod.yml`, `ansible/roles/deploy/tasks/main.yml`, `scripts/check-monitoring-exposure.sh`, `docs/deployment.md`, `ansible/templates/` (Tailscale Serve/ACL documentation or templates)
- **Implementation Steps:** Create an internal monitoring network; keep Prometheus/Grafana/Alertmanager/Loki/exporters off public host ports; expose them through Tailscale Serve/MagicDNS or a Tailscale-IP-bound proxy; remove or restrict unintended public bindings; document `tag:monitoring` and `tag:admin` ACL rules; add a deployment assertion for listening addresses and Compose host mappings.
- **Tailscale Access / Security Check:** Confirm monitoring UIs are reachable only through tailnet HTTPS names or approved Tailscale IPs; forbid Funnel and `0.0.0.0` monitoring bindings; keep credentials/ACL secrets outside git.
- **Verification / Test Command:** `docker compose -f docker-compose.prod.yml -f docker-compose.monitoring.yml config`; `bash scripts/check-monitoring-exposure.sh`; `ss -lntp`; `tailscale status`; `tailscale serve status`.
- **Counterbalancing Metric:** Pair monitoring reachability with an external non-sensitive probe that verifies the public internet cannot reach monitoring ports, preventing a false “private” status based only on local configuration.

#### M-02: Add private liveness/readiness and dependency checks

- **Layer:** `Reliability`
- **Priority:** `High`
- **Files to Create/Modify:** `src/shop/views/health.py`, `src/settings/urls.py`, `src/shop/tests/test_health.py`, `docker-compose.prod.yml`, `ansible/roles/deploy/tasks/main.yml`
- **Implementation Steps:** Add separate cheap liveness and dependency-aware readiness endpoints; return structured status and no secrets; include database/cache checks in readiness; add the web Compose health check; run a post-deploy readiness smoke check.
- **Tailscale Access / Security Check:** Keep health routes internal or require the same tailnet-only proxy path; do not expose dependency details on public unauthenticated endpoints.
- **Verification / Test Command:** `poetry run pytest -q src/shop/tests/test_health.py`; `curl --fail https://<tailnet-monitoring-name>/health/ready`; `docker compose -f docker-compose.prod.yml config`.
- **Counterbalancing Metric:** Pair readiness success with dependency error rate and restart count so a permanently shallow health endpoint cannot hide degraded dependencies.

#### M-03: Instrument RED and Four Golden Signals with histograms

- **Layer:** `Reliability`
- **Priority:** `High`
- **Files to Create/Modify:** `pyproject.toml`, `poetry.lock`, `src/shop/metrics.py`, `src/shop/middleware.py`, `src/settings/urls.py`, `src/shop/tests/test_metrics.py`, `docker-compose.monitoring.yml`
- **Implementation Steps:** Add a maintained metrics client; record request rate, successful and failed duration histograms, status classes, exception counts, route templates, and release labels; expose a restricted Prometheus endpoint; avoid raw paths and high-cardinality user data; add explicit instrumentation hooks for implicit invalid responses.
- **Tailscale Access / Security Check:** Bind `/metrics` to an internal network or loopback/Tailscale proxy only; require network-level tailnet restriction and do not publish a metrics host port.
- **Verification / Test Command:** `poetry run pytest -q src/shop/tests/test_metrics.py`; `curl --fail https://<tailnet-monitoring-name>/metrics | grep -E 'request|error|duration'`; `docker compose -f docker-compose.monitoring.yml config`.
- **Counterbalancing Metric:** Pair request rate and latency improvements with 5xx, implicit-invalid, and saturation rates to prevent gaming through dropped work or fast failures.

#### M-04: Add structured request logging and correlation IDs

- **Layer:** `Reliability`
- **Priority:** `High`
- **Files to Create/Modify:** `src/shop/middleware.py`, `src/settings/settings.py`, `src/shop/tests/test_logging.py`, `docs/security/audit-logging.md`
- **Implementation Steps:** Generate or validate a bounded request/correlation ID; emit structured request completion events with route template, status, duration, release, and outcome; redact cookies, tokens, VINs, email addresses, and request bodies; preserve the existing security logger; document retention and query fields.
- **Tailscale Access / Security Check:** Keep log aggregation and its UI on the internal monitoring network behind Tailscale; never return correlation logs from a public endpoint.
- **Verification / Test Command:** `poetry run pytest -q src/shop/tests/test_logging.py`; issue a request through the tailnet and verify one redacted structured event contains the same correlation ID.
- **Counterbalancing Metric:** Pair log volume and trace coverage with dropped-log count and request error rate so verbosity is not mistaken for observability.

#### M-05: Define initial SLOs and multi-window burn-rate alerts

- **Layer:** `Reliability`
- **Priority:** `High`
- **Files to Create/Modify:** `monitoring/prometheus/recording-rules.yml`, `monitoring/alertmanager/alerts.yml`, `monitoring/grafana/dashboards/service-slo.json`, `docs/operations/slo.md`
- **Implementation Steps:** Define availability and successful-request latency SLIs; record p50/p95/p99 and error-budget consumption; configure multi-window burn-rate alerts; distinguish page, ticket, and informational routes; include failed latency and implicit-invalid panels.
- **Tailscale Access / Security Check:** Alertmanager and Grafana remain internal/no-public-port and are reachable only through Tailscale HTTPS; notifications must not include sensitive request data.
- **Verification / Test Command:** `docker compose -f docker-compose.monitoring.yml config`; `promtool check rules monitoring/prometheus/recording-rules.yml monitoring/alertmanager/alerts.yml`; query the dashboard through the tailnet.
- **Counterbalancing Metric:** Pair every latency/availability SLO with CFR, saturation, and user task success so an SLO is not improved by rejecting work.

#### M-06: Add host/container saturation and backup freshness telemetry

- **Layer:** `Tailscale Infra`
- **Priority:** `High`
- **Files to Create/Modify:** `docker-compose.monitoring.yml`, `monitoring/prometheus/recording-rules.yml`, `scripts/backup-database.sh`, `scripts/backup-media.sh`, `ansible/roles/deploy/tasks/main.yml`, `docs/deployment.md`
- **Implementation Steps:** Add private node/container exporters or an equivalent host telemetry path; emit CPU, memory, filesystem, container restart, backup success, backup age, and backup size metrics; add restore-drill metadata; define capacity alerts based on trends and saturation, not one static spike.
- **Tailscale Access / Security Check:** Exporters have no public host ports; Prometheus scrapes over the internal network; Grafana/Alertmanager use Tailscale Serve only.
- **Verification / Test Command:** `docker compose -f docker-compose.monitoring.yml config`; run a test backup and query freshness; `promtool check rules monitoring/prometheus/recording-rules.yml`; `ss -lntp`.
- **Counterbalancing Metric:** Pair utilisation with request rate, queue/latency, and completed work so overprovisioning or throttling is visible.

#### M-07: Create an immutable deployment ledger

- **Layer:** `Delivery`
- **Priority:** `High`
- **Files to Create/Modify:** `ansible/roles/deploy/tasks/main.yml`, `ansible/roles/app/tasks/main.yml`, `scripts/record-deployment.py`, `src/shop/management/commands/` or `monitoring/deployments/`, `docs/operations/deployments.md`
- **Implementation Steps:** Record service, environment, release, commit SHA, first commit time, planned/hotfix/rollback flags, incident ID, start/live/completion times, outcome, failure class, rollback reference, and verification result; separate production deploys from staging, CI retries, and no-op reconciliations; append rollback rows rather than mutating originals.
- **Tailscale Access / Security Check:** Store the ledger in the private operational datastore or internal metrics/logging network; expose analytics only through tailnet dashboards; do not include developer identity rankings.
- **Verification / Test Command:** Run a dry-run planned deploy and a failed-then-rollback fixture; query both immutable rows; `ansible-playbook --syntax-check -i ansible/inventory.yml ansible/playbook.yml`.
- **Counterbalancing Metric:** Pair deployment frequency with CFR, deployment rework rate, rollback count, and post-deploy SLO burn.

#### M-08: Add production post-deploy smoke and rollback verification

- **Layer:** `Delivery`
- **Priority:** `High`
- **Files to Create/Modify:** `ansible/roles/deploy/tasks/main.yml`, `scripts/post-deploy-smoke.sh`, `scripts/rollback-verify.sh`, `docs/deployment.md`
- **Implementation Steps:** Verify tailnet-only readiness, authentication entry, a safe read-only page, metrics scrape, database/cache readiness, and static assets; record each check in the deployment ledger; make rollback evidence explicit and link it with `rollback_of`.
- **Tailscale Access / Security Check:** Smoke requests target the Tailscale HTTPS name or private host address, never a public monitoring port; fail deployment if monitoring is reachable outside the tailnet.
- **Verification / Test Command:** `bash scripts/post-deploy-smoke.sh`; execute the rollback verification in a staging/test deployment; inspect ledger rows.
- **Counterbalancing Metric:** Pair successful smoke checks with subsequent 30-minute error-budget burn and incident rate.

### Phase 2 — Product, delivery, quality, and cost analytics

#### M-09: Compute DORA service-level metrics

- **Layer:** `Delivery`
- **Priority:** `Medium`
- **Files to Create/Modify:** `monitoring/deployments/dora.py`, `monitoring/grafana/dashboards/dora.json`, `docs/operations/deployments.md`, `src/shop/tests/test_dora_metrics.py`
- **Implementation Steps:** Compute first commit-to-live change lead time, production deployment frequency, failed deployment recovery time, CFR, and deployment rework rate from the ledger; scope by service/environment; exclude CI retries/no-ops and preserve hotfix/rollback semantics.
- **Tailscale Access / Security Check:** DORA dashboard is tailnet-only and aggregates by service/app, never by individual developer.
- **Verification / Test Command:** `poetry run pytest -q src/shop/tests/test_dora_metrics.py`; load synthetic ledger fixtures and compare expected calculations.
- **Counterbalancing Metric:** Display all five measures together; never show deployment frequency without CFR and rework.

#### M-10: Add API consumer, TTFC, and error segmentation telemetry

- **Layer:** `Web UX`
- **Priority:** `Medium`
- **Files to Create/Modify:** `src/shop/metrics.py`, API view modules under `src/shop/views/`, `src/shop/tests/test_metrics.py`, `monitoring/grafana/dashboards/api.json`
- **Implementation Steps:** Define API route contracts; record time to first call, unique consumer classes, rolling 28-day usage, request counts, and separate 4xx/5xx rates; use privacy-safe consumer identifiers or tenant classes rather than raw user identity.
- **Tailscale Access / Security Check:** API metrics remain internal; dashboards are tailnet-only; no PII or token values enter labels.
- **Verification / Test Command:** `poetry run pytest -q src/shop/tests/test_metrics.py`; query a synthetic 28-day fixture and validate 4xx/5xx segmentation.
- **Counterbalancing Metric:** Pair API adoption with task success, latency, and 5xx rate.

#### M-11: Add field RUM and lab Core Web Vitals budgets

- **Layer:** `Web UX`
- **Priority:** `Medium`
- **Files to Create/Modify:** `package.json`, `package-lock.json`, `src/shop/static/shop/js/web_vitals.js`, templates under `src/shop/templates/`, `.github/workflows/web-performance.yml`, `lighthouserc.*`, `docs/development.md`
- **Implementation Steps:** Capture LCP, INP, CLS, TTFB, and FCP at p75; segment mobile/desktop and route template; use privacy-minimized sampling; add Lighthouse CI and bundle-size budgets; report thresholds of LCP 2.5s, INP 200ms, CLS 0.1, TTFB 0.8s, and FCP 1.8s as targets, not noisy page alerts.
- **Tailscale Access / Security Check:** RUM ingestion must use a privacy-reviewed endpoint and must not expose a monitoring UI publicly; internal dashboards remain tailnet-only. Do not collect form values or PII.
- **Verification / Test Command:** `npm ci`; `npm run lint`; `npx lhci autorun`; run the E2E suite at mobile and desktop viewports.
- **Counterbalancing Metric:** Pair Web Vitals with task completion and server-side p95/error rate so visual optimisation does not harm reliability or task success.

#### M-12: Instrument privacy-safe HEART actions

- **Layer:** `Web UX`
- **Priority:** `Medium`
- **Files to Create/Modify:** relevant templates and JS under `src/shop/templates/` and `src/shop/static/shop/js/`, `src/shop/tests/`, `docs/privacy/` or `docs/security/`
- **Implementation Steps:** Identify a small set of key actions such as sign-in, fleet selection, work-job creation, report completion, and attachment upload; measure task success, adoption, and retention with anonymous/coarse dimensions; document consent, retention, and deletion rules.
- **Tailscale Access / Security Check:** Keep analytics dashboards private to Tailscale and prohibit PII, VINs, email addresses, and raw free text in events.
- **Verification / Test Command:** Add focused browser/unit assertions for emitted event names and redaction; run `make test` and inspect a synthetic event payload.
- **Counterbalancing Metric:** Pair adoption/retention with task failure, support/incident rate, and performance.

#### M-13: Track CI duration and flaky-test rate

- **Layer:** `Code Health & AppSec`
- **Priority:** `Medium`
- **Files to Create/Modify:** `.github/workflows/test.yml`, `scripts/ci_metrics.py`, `monitoring/grafana/dashboards/ci.json`, `docs/development.md`
- **Implementation Steps:** Emit job duration, queue time, retry count, test identifier, and outcome; calculate flaky rate over a rolling window; quarantine tests only above the agreed 5% threshold with an owner and expiry; keep coverage as a floor.
- **Tailscale Access / Security Check:** CI dashboards contain no secrets and are exposed only through the private monitoring UI or GitHub permissions; do not rank developers.
- **Verification / Test Command:** Run the workflow on a branch, inspect generated metrics, and execute `make test`; validate a synthetic flaky-test fixture.
- **Counterbalancing Metric:** Pair shorter CI duration with retry rate, flaky rate, escaped defects, and mutation score.

#### M-14: Add complexity × churn and duplication trend checks

- **Layer:** `Code Health & AppSec`
- **Priority:** `Low`
- **Files to Create/Modify:** `pyproject.toml`, `.github/workflows/test.yml`, `scripts/code_health_metrics.py`, `monitoring/grafana/dashboards/code-health.json`, `docs/development.md`
- **Implementation Steps:** Calculate file/module complexity, recent 2–4 week churn, change concentration, and duplicated blocks; report hotspots by file/module and service, not individual contributor; establish review thresholds and trend alerts.
- **Tailscale Access / Security Check:** Code-health dashboards remain internal and contain no personal performance ranking.
- **Verification / Test Command:** `poetry run ruff check .`; run the code-health script against a fixture repository; validate dashboard queries.
- **Counterbalancing Metric:** Pair churn/complexity with defect rate, test quality, and delivered task success.

#### M-15: Complete SAST, SCA, secret, and image scanning

- **Layer:** `Code Health & AppSec`
- **Priority:** `High`
- **Files to Create/Modify:** `.github/workflows/security.yml`, `.github/dependabot.yml`, `Dockerfile`, `docker-compose.prod.yml`, `docs/security/metrics.md`
- **Implementation Steps:** Add SAST with an 80–90% code-path target, Python/npm/container SCA with 90–95% dependency coverage, secret scanning, image scanning, SARIF retention, severity SLAs, vulnerability MTTR, and escaped-vulnerability tracking; add npm Dependabot; avoid moving test-only packages without validating runtime packaging.
- **Tailscale Access / Security Check:** Security dashboards and SARIF aggregation are private to repository permissions or tailnet-only operations UI; never publish findings containing secrets.
- **Verification / Test Command:** `gh workflow run security.yml`; run the configured scanners locally where supported; verify SARIF uploads and a safe test fixture.
- **Counterbalancing Metric:** Pair scan coverage and finding closure time with false-positive rate and vulnerability escape rate.

#### M-16: Add resource limits and external-call cost dimensions

- **Layer:** `FinOps`
- **Priority:** `Medium`
- **Files to Create/Modify:** `docker-compose.prod.yml`, `src/shop/services/google_drive.py`, email integration modules, `src/shop/metrics.py`, `monitoring/grafana/dashboards/finops.json`, `docs/operations/costs.md`
- **Implementation Steps:** Set tested CPU/memory bounds; record external-call counts, duration, retry, outcome, feature, and coarse tenant class; maintain a price table outside application secrets; calculate cost per active user/request and identify email/storage cost drivers.
- **Tailscale Access / Security Check:** FinOps dashboards and price data are tailnet-only; do not record message bodies, addresses, credentials, or raw tenant identity.
- **Verification / Test Command:** `docker compose -f docker-compose.prod.yml config`; run service tests with mocked external clients; validate cost calculations against fixed fixtures.
- **Counterbalancing Metric:** Pair cost per request with latency, success rate, task success, and resource saturation.

### Phase 3 — Operational maturity and continuous verification

#### M-17: Add incident lifecycle and recurrence metrics

- **Layer:** `Reliability`
- **Priority:** `Medium`
- **Files to Create/Modify:** `monitoring/incidents/`, `monitoring/grafana/dashboards/incidents.json`, `docs/operations/incidents.md`, `src/shop/tests/`
- **Implementation Steps:** Define incident IDs and timestamps for detection, acknowledgement, mitigation, recovery, and closure; compute MTTD, MTTR, recurrence rate, and error-budget impact; link incidents to deployment ledger rows without exposing personal rankings.
- **Tailscale Access / Security Check:** Incident UI and alert history are tailnet-only or protected by approved GitHub/operator access; redact customer data from incident payloads.
- **Verification / Test Command:** Load synthetic incidents and assert MTTD/MTTR/recurrence calculations; trigger a non-production alert through the tailnet.
- **Counterbalancing Metric:** Pair lower MTTR with recurrence rate and post-incident defect escape rate.

#### M-18: Automate rollback and tailnet exposure regression tests

- **Layer:** `Delivery`
- **Priority:** `High`
- **Files to Create/Modify:** `.github/workflows/operations.yml`, `scripts/check-monitoring-exposure.sh`, `scripts/post-deploy-smoke.sh`, `scripts/rollback-verify.sh`, `docs/operations/runbooks/`
- **Implementation Steps:** Add staged rollback drills; validate immutable deployment rows; inspect Compose bindings, `ss`, firewall/Tailscale Serve state, ACL tags, and HTTPS certificates; test that public probes cannot reach monitoring ports and that tailnet probes can.
- **Tailscale Access / Security Check:** Fail closed if any monitoring UI, exporter, `/metrics`, or alert endpoint binds publicly; require MagicDNS/Tailscale HTTPS and approved ACL tags.
- **Verification / Test Command:** `docker compose config`; `bash scripts/check-monitoring-exposure.sh`; `tailscale serve status`; `ss -lntp`; run the staged rollback workflow.
- **Counterbalancing Metric:** Pair rollback speed with rollback frequency, CFR, and post-rollback SLO burn.

#### M-19: Add capacity forecasting and restore-drill evidence

- **Layer:** `Tailscale Infra`
- **Priority:** `Low`
- **Files to Create/Modify:** `monitoring/prometheus/recording-rules.yml`, `monitoring/grafana/dashboards/capacity.json`, `scripts/restore-from-snapshot.sh`, `docs/operations/backups.md`
- **Implementation Steps:** Forecast CPU, memory, database, media, and backup growth; schedule restore drills; record restore duration and data-loss window; alert on trend-based exhaustion and stale backups.
- **Tailscale Access / Security Check:** Backup dashboards and restore controls are tailnet-only and require admin ACL membership; never expose database or backup endpoints.
- **Verification / Test Command:** Run a non-production restore drill, validate snapshot freshness, and query forecast panels through Tailscale.
- **Counterbalancing Metric:** Pair capacity headroom with actual utilisation, request growth, cost, and restore success.

## Recommended implementation order

Implement `M-01` before any monitoring service or endpoint. Then implement `M-02` through `M-08` as the smallest end-to-end baseline: private access, health, RED metrics, structured logs, SLO alerts, saturation/backup signals, and deployment evidence. Only after those checks pass should `M-09` through `M-16` add analytics and quality/cost dimensions. Finish with `M-17` through `M-19` once real operational history exists.

## Acceptance gate for Phase 1

Phase 1 is complete only when all of the following are true:

- `docker compose config` shows no public host port for Prometheus, Grafana, Alertmanager, Loki, exporters, or `/metrics`.
- `ss -lntp` confirms monitoring listeners are loopback, a Tailscale IP, or an internal container network.
- Tailscale Serve/MagicDNS and ACL documentation identify the approved monitoring names and operator groups.
- Health and metrics tests pass, including dependency failure cases and redaction/correlation checks.
- Prometheus rules pass `promtool check rules`.
- The dashboard presents the 12 baseline metric families by service/environment and shows SLO error budget.
- A deployment fixture proves planned, hotfix, rollback, incident-linked, failed, and no-op/retry rows are distinguishable and immutable.
- A post-deploy smoke test and a public-exposure regression test both pass.
