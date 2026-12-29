from django.test import TestCase
from django.urls import reverse


class MetricsEndpointTests(TestCase):
    def test_metrics_is_public_and_contains_only_low_cardinality_metrics(self):
        response = self.client.get(reverse("metrics"))

        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response["Content-Type"])
        self.assertIn("open_car_fleet_build_info", response.content.decode())
        self.assertNotIn("email", response.content.decode().lower())

    def test_metrics_rejects_non_get_requests(self):
        response = self.client.post(reverse("metrics"))

        self.assertEqual(response.status_code, 405)
