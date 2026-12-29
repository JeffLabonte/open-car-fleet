from unittest.mock import patch

from django.core.cache import caches
from django.db.utils import OperationalError
from django.test import TestCase
from django.urls import reverse
from redis.exceptions import RedisError


class HealthEndpointTests(TestCase):
    def test_liveness_does_not_require_dependencies(self):
        with patch("shop.views.health.connection.ensure_connection", side_effect=OperationalError):
            response = self.client.get(reverse("health-live"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_readiness_reports_ok_when_dependencies_are_available(self):
        response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_readiness_returns_unavailable_when_database_fails(self):
        with patch("shop.views.health.connection.ensure_connection", side_effect=OperationalError):
            response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})

    def test_readiness_returns_unavailable_when_cache_fails(self):
        cache = caches["ratelimit"]
        with patch.object(cache, "set", side_effect=RedisError):
            response = self.client.get(reverse("health-ready"))

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "unavailable"})
