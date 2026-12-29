import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from shop.cutover import CutoverConfig, CutoverEvidence, evaluate_gates, rollback_triggers


class CutoverPolicyTests(TestCase):
    def test_preserves_django_owned_auth_media_and_operational_routes(self):
        config = CutoverConfig(mode="react", nginx_config="nginx.conf.react")

        self.assertEqual(config.owner_for("/"), "react")
        self.assertEqual(config.owner_for("/api/v1/fleets"), "fastapi")
        self.assertEqual(config.owner_for("/login/"), "django")
        self.assertEqual(config.owner_for("/attachments/123/file/"), "django")
        self.assertEqual(config.owner_for("/metrics"), "django")

    def test_rollback_mode_routes_application_pages_to_django(self):
        config = CutoverConfig(mode="django", nginx_config="nginx.conf.rollback")

        self.assertEqual(config.owner_for("/"), "django")
        self.assertEqual(config.owner_for("/cars/"), "django")
        self.assertEqual(config.owner_for("/api/v1/me"), "fastapi")

    @patch.dict(os.environ, {"WEB_CUTOVER_MODE": "invalid"}, clear=False)
    def test_rejects_unknown_cutover_mode(self):
        with self.assertRaises(ValueError):
            CutoverConfig.from_env()

    @patch.dict(
        os.environ,
        {"WEB_CUTOVER_MODE": "react", "WEB_NGINX_CONFIG": "nginx.conf"},
        clear=False,
    )
    def test_rejects_mismatched_route_configuration(self):
        with self.assertRaises(ValueError):
            CutoverConfig.from_env()

    def test_gate_and_rollback_thresholds_are_distinct(self):
        passing = CutoverEvidence(0.996, 0.011, 1500, True, True, True, True, True)
        self.assertFalse(evaluate_gates(passing)["passed"])
        self.assertEqual(rollback_triggers(passing), [])

        rollback = CutoverEvidence(0.979, 0.021, 1501, True, True, True, True, True)
        self.assertEqual(
            rollback_triggers(rollback),
            ["parity_below_98_percent", "error_rate_above_2_percent"],
        )


class CutoverGateScriptTests(TestCase):
    def test_gate_script_emits_evidence_for_operators(self):
        root = Path(__file__).resolve().parents[3]
        evidence = root / "src" / "shop" / "tests" / "cutover-evidence.json"
        try:
            evidence.write_text(
                json.dumps(
                    {
                        "parity": 0.999,
                        "error_rate": 0.001,
                        "p95_latency_ms": 400,
                        "authz": True,
                        "localization": True,
                        "media": True,
                        "backup": True,
                        "rollback": True,
                    }
                ),
                encoding="utf-8",
            )
            result = subprocess.run(
                [sys.executable, str(root / "scripts" / "cutover-gate.py"), "--evidence", str(evidence)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn('"passed": true', result.stdout)
        finally:
            evidence.unlink(missing_ok=True)
