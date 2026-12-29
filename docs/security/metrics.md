<!-- docs-review: 2026-12-29 -->

# CI, code-health, and vulnerability metrics

The repository measures delivery quality at workflow and repository scope only.
It does not publish developer-level rankings, commit counts, lines changed by a
person, or individual cycle times.

`scripts/ci_metrics.py` converts JUnit reports into CI duration, failures,
skipped tests, retry count, and flaky-test-rate metrics. A flaky rate above 5%
is a quarantine signal, not a reason to hide failures.

`scripts/code_health_metrics.py` measures recent repository churn, approximate
Python branching complexity, repeated five-line blocks, vulnerability MTTR,
and vulnerability escape rate. Vulnerability records are durable JSONL records
with `detected_at`, `fixed_at`, and `escaped` fields; scanner output is retained
as CI artifacts/SARIF for auditability.

Dashboards pair delivery speed with failure rate, rework, test health, and
security posture so no single metric becomes an optimisation target.
