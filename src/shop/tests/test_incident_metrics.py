from django.test import SimpleTestCase

from scripts.incident_metrics import render


class IncidentMetricsTests(SimpleTestCase):
    def test_render_calculates_recurrence_and_lifecycle_metrics(self):
        output = render(
            [
                {
                    "service": "web",
                    "started_at": "2026-01-01T00:00:00+00:00",
                    "detected_at": "2026-01-01T00:01:00+00:00",
                    "acknowledged_at": "2026-01-01T00:02:00+00:00",
                    "recovered_at": "2026-01-01T00:06:00+00:00",
                    "error_budget_impact_seconds": 60,
                },
                {
                    "service": "web",
                    "started_at": "2026-01-02T00:00:00+00:00",
                    "detected_at": "2026-01-02T00:01:00+00:00",
                    "acknowledged_at": "2026-01-02T00:02:00+00:00",
                    "recovered_at": "2026-01-02T00:06:00+00:00",
                    "recurrence_of": "incident-1",
                },
            ]
        )

        self.assertIn('open_car_fleet_incident_recurrence_rate{service="web"} 0.5', output)
        self.assertIn('open_car_fleet_incident_mttd_seconds{service="web"} 60.0', output)
        self.assertNotIn("email", output)
