import json
import os
import subprocess
import sys
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from shop.cutover import (
    CutoverConfig,
    CutoverEvidence,
    confined_path,
    evaluate_gates,
    load_evidence,
    rollback_triggers,
    write_private_file,
)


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
        {"WEB_CUTOVER_MODE": "react", "WEB_NGINX_CONFIG": "unsupported.conf"},
        clear=False,
    )
    def test_rejects_unknown_nginx_configuration(self):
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

    @patch.dict(
        os.environ,
        {"WEB_CUTOVER_MODE": "react", "WEB_NGINX_CONFIG": "nginx.conf.react"},
        clear=False,
    )
    def test_accepts_matching_route_configuration(self):
        self.assertEqual(CutoverConfig.from_env(), CutoverConfig("react", "nginx.conf.react"))

    def test_gate_and_rollback_thresholds_are_distinct(self):
        passing = CutoverEvidence(0.996, 0.011, 1500, True, True, True, True, True)
        self.assertFalse(evaluate_gates(passing)["passed"])
        self.assertEqual(rollback_triggers(passing), [])

        rollback = CutoverEvidence(0.979, 0.021, 1501, True, True, True, True, True)
        self.assertEqual(
            rollback_triggers(rollback),
            ["parity_below_98_percent", "error_rate_above_2_percent"],
        )

    def test_each_failed_gate_is_reported(self):
        cases = (
            ("parity", CutoverEvidence(0.994, 0, 0, True, True, True, True, True)),
            ("error_rate", CutoverEvidence(1, 0.011, 0, True, True, True, True, True)),
            ("p95_latency_ms", CutoverEvidence(1, 0, 1501, True, True, True, True, True)),
            ("authz", CutoverEvidence(1, 0, 0, False, True, True, True, True)),
            ("localization", CutoverEvidence(1, 0, 0, True, False, True, True, True)),
            ("media", CutoverEvidence(1, 0, 0, True, True, False, True, True)),
            ("backup", CutoverEvidence(1, 0, 0, True, True, True, False, True)),
            ("rollback", CutoverEvidence(1, 0, 0, True, True, True, True, False)),
        )
        for gate, evidence in cases:
            result = evaluate_gates(evidence)
            self.assertFalse(result["passed"])
            self.assertIn(gate, result["failures"])

    def test_all_rollback_triggers_are_reported(self):
        evidence = CutoverEvidence(0.979, 0.021, 0, False, True, False, False, False)

        self.assertEqual(
            rollback_triggers(evidence),
            [
                "parity_below_98_percent",
                "error_rate_above_2_percent",
                "authorization_regression",
                "media_regression",
                "rollback_evidence_missing",
            ],
        )

    def test_evidence_paths_are_confined_and_symlinks_are_rejected(self):
        root = Path.cwd() / "src" / "shop" / "tests"
        safe = root / "cutover-safe-evidence.json"
        link = root / "cutover-evidence-link.json"
        outside_link = root / "cutover-evidence-outside-link.json"
        private = root / "cutover-private-metrics.prom"
        safe.write_text(
            json.dumps(
                {
                    "parity": 1,
                    "error_rate": 0,
                    "p95_latency_ms": 0,
                    "authz": True,
                    "localization": True,
                    "media": True,
                    "backup": True,
                    "rollback": True,
                }
            ),
            encoding="utf-8",
        )
        try:
            self.assertEqual(load_evidence(safe, root).parity, 1)
            with self.assertRaises(ValueError):
                confined_path(Path("../test_cutover.py"), root)
            with self.assertRaises(ValueError):
                confined_path(root.parent / "test_cutover.py", root)
            link.symlink_to(safe)
            with self.assertRaises(ValueError):
                load_evidence(link, root)
            outside_link.symlink_to("/etc/passwd")
            with self.assertRaises(ValueError):
                confined_path(outside_link, root)
            write_private_file(private, "cutover 1\n")
            self.assertEqual(private.read_text(encoding="utf-8"), "cutover 1\n")
            with self.assertRaises(ValueError):
                load_evidence(root / "missing-evidence.json", root)
        finally:
            safe.unlink(missing_ok=True)
            link.unlink(missing_ok=True)
            outside_link.unlink(missing_ok=True)
            private.unlink(missing_ok=True)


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
