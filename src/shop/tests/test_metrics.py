from django.test import TestCase
from django.urls import reverse

from shop.metrics import record_external_call, record_policy_violation, record_web_vital


class MetricsEndpointTests(TestCase):
    def test_metrics_is_public_and_contains_only_low_cardinality_metrics(self):
        response = self.client.get(reverse("metrics"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response["Content-Type"])
        self.assertIn("open_car_fleet_build_info", response.content.decode())
        self.assertNotIn("email", response.content.decode().lower())

    def test_request_metrics_use_route_templates_and_bounded_labels(self):
        self.client.get(reverse("health-live"))
        response = self.client.get(reverse("metrics"))
        body = response.content.decode()

        self.assertIn('route="health/live/"', body)
        self.assertIn('method="GET"', body)
        self.assertNotIn("testserver", body)
        self.assertNotIn("127.0.0.1", body)

    def test_metrics_rejects_non_get_requests(self):
        response = self.client.post(reverse("metrics"))

        self.assertEqual(response.status_code, 405)

    def test_policy_metric_rejects_unbounded_identifiers(self):
        with self.assertRaises(ValueError):
            record_policy_violation("email@example.com")

    def test_ux_event_accepts_only_bounded_web_vital_payloads(self):
        response = self.client.post(
            reverse("shop-ux-event"),
            data='{"type":"web_vital","metric":"LCP","value":1.2,"device_class":"desktop"}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 204)
        metrics = self.client.get(reverse("metrics")).content.decode()
        self.assertIn('metric="LCP"', metrics)
        self.assertIn('device_class="desktop"', metrics)

    def test_ux_event_rejects_pii_shaped_or_unbounded_values(self):
        response = self.client.post(
            reverse("shop-ux-event"),
            data='{"type":"web_vital","metric":"email","value":1,"device_class":"desktop"}',
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 400)
        with self.assertRaises(ValueError):
            record_web_vital("LCP", 601, "desktop")

    def test_external_call_metrics_reject_unbounded_labels(self):
        record_external_call("mailersend", "fleet_invitation", "success", 0.2)
        with self.assertRaises(ValueError):
            record_external_call("mailersend", "email@example.com", "success", 0.2)
