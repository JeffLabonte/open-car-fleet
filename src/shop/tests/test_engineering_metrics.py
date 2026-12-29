import tempfile
from pathlib import Path

from django.test import SimpleTestCase

from scripts.ci_metrics import collect, write_metrics


class EngineeringMetricsTests(SimpleTestCase):
    def test_ci_metrics_convert_junit_without_developer_labels(self):
        with tempfile.TemporaryDirectory() as directory:
            directory_path = Path(directory)
            report = directory_path / "junit.xml"
            output = directory_path / "metrics.prom"
            report.write_text('<testsuite tests="4" failures="1" errors="0" skipped="1" time="2.5" />')

            write_metrics(collect(report), "unit", output, retries=2, flaky_rate=0.05)

            metrics = output.read_text()
            self.assertIn('workflow="unit"', metrics)
            self.assertIn('open_car_fleet_ci_duration_seconds{workflow="unit"} 2.500', metrics)
            self.assertNotIn("author", metrics)
            self.assertNotIn("email", metrics)
