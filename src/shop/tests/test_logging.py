import json
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse


class RequestLoggingTests(TestCase):
    def test_request_id_is_generated_and_returned(self):
        response = self.client.get(reverse("health-live"))

        request_id = response["X-Request-ID"]
        self.assertRegex(request_id, r"^[A-Za-z0-9._-]{1,64}$")

    def test_valid_request_id_is_preserved(self):
        response = self.client.get(reverse("health-live"), HTTP_X_REQUEST_ID="incident-123")

        self.assertEqual(response["X-Request-ID"], "incident-123")

    def test_invalid_request_id_is_replaced(self):
        response = self.client.get(reverse("health-live"), HTTP_X_REQUEST_ID="email@example.com")

        self.assertNotEqual(response["X-Request-ID"], "email@example.com")
        self.assertNotIn("@", response["X-Request-ID"])

    @patch("shop.metrics.request_logger")
    def test_completion_log_contains_only_allowlisted_fields(self, request_logger):
        self.client.get(reverse("health-live"), HTTP_X_REQUEST_ID="audit-42")

        event = request_logger.info.call_args.kwargs["extra"]["structured"]
        self.assertEqual(event["request_id"], "audit-42")
        self.assertEqual(event["route"], "health/live/")
        self.assertEqual(event["outcome"], "success")
        self.assertNotIn("email", json.dumps(event).lower())
        self.assertNotIn("cookie", json.dumps(event).lower())
        self.assertNotIn("token", json.dumps(event).lower())
