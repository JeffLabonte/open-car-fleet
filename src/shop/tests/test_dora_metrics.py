import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

SCRIPT = Path(__file__).resolve().parents[3] / "scripts" / "record-deployment.py"
SPEC = importlib.util.spec_from_file_location("record_deployment", SCRIPT)
record_deployment = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(record_deployment)


class DORAMetricsTests(TestCase):
    def test_report_excludes_ci_retries_and_no_ops(self):
        with TemporaryDirectory() as directory:
            ledger = Path(directory) / "deployments.jsonl"
            base = {
                "deployment_id": "deploy-1",
                "service": "web",
                "environment": "production",
                "release": "r1",
                "commit_sha": "a" * 40,
                "first_commit_at": "2026-01-01T00:00:00Z",
                "completed_at": "2026-01-01T01:00:00Z",
                "live_at": "2026-01-01T00:30:00Z",
                "outcome": "success",
            }
            record_deployment.append_event(ledger, base)
            record_deployment.append_event(ledger, {**base, "deployment_id": "ci", "ci_retry": True})
            record_deployment.append_event(ledger, {**base, "deployment_id": "noop", "no_op": True})

            report = record_deployment.build_report(record_deployment.load_events(ledger))

        self.assertEqual(report["services"]["web"]["deployment_frequency"], 1)
        self.assertEqual(report["services"]["web"]["change_lead_time_seconds_mean"], 1800)

    def test_rollback_is_new_event_and_rework_is_counted(self):
        with TemporaryDirectory() as directory:
            ledger = Path(directory) / "deployments.jsonl"
            failed = {
                "deployment_id": "deploy-failed",
                "service": "web",
                "environment": "production",
                "release": "r2",
                "commit_sha": "b" * 40,
                "first_commit_at": "2026-01-02T00:00:00Z",
                "completed_at": "2026-01-02T01:00:00Z",
                "live_at": "2026-01-02T00:30:00Z",
                "outcome": "failure",
            }
            rollback = {
                **failed,
                "event_id": None,
                "deployment_id": "rollback-1",
                "rollback": True,
                "rollback_reference": "deploy-failed",
                "completed_at": "2026-01-02T01:15:00Z",
                "outcome": "success",
            }
            record_deployment.append_event(ledger, failed)
            record_deployment.append_event(ledger, rollback)
            events = record_deployment.load_events(ledger)
            report = record_deployment.build_report(events)

        self.assertEqual(len(events), 2)
        self.assertEqual(report["services"]["web"]["change_fail_rate"], 0.5)
        self.assertEqual(report["services"]["web"]["deployment_rework_rate"], 0.5)
        self.assertEqual(report["services"]["web"]["failed_deployment_recovery_time_seconds_mean"], 900)
        self.assertEqual(events[0]["deployment_id"], "deploy-failed")
