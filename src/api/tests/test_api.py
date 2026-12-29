from unittest.mock import patch

from django.test import TransactionTestCase
from fastapi.testclient import TestClient

from api.main import app
from shop.auth import HankoAuthenticationError
from shop.models.car import Car
from shop.models.fleet import Fleet, FleetMembership
from shop.models.user import ShopUser


class APITests(TransactionTestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.api_client = TestClient(app)

    def setUp(self):
        self.user = ShopUser.objects.create_user(
            username="api-user",
            email="api@example.com",
            hanko_id="api-hanko-id",
        )
        self.fleet = Fleet.objects.create(name="API fleet", created_by=self.user)
        FleetMembership.objects.create(
            fleet=self.fleet,
            user=self.user,
            role=FleetMembership.ROLE_OWNER,
        )
        self.car = Car.objects.create(fleet=self.fleet, make="Ford", model="Focus")

    def test_liveness_is_public(self):
        response = self.api_client.get("/health/live")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_readiness_reports_database_health(self):
        response = self.api_client.get("/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})

    @patch("api.main.connection")
    def test_readiness_fails_closed(self, connection):
        connection.ensure_connection.side_effect = RuntimeError("database down")
        response = self.api_client.get("/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "database_unavailable")

    def test_protected_endpoint_requires_authentication(self):
        response = self.api_client.get("/api/v1/me")

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "missing_authentication")

    @patch("api.auth.fetch_hanko_userinfo", side_effect=HankoAuthenticationError("network"))
    def test_invalid_hanko_session_returns_stable_error(self, _validate):
        response = self.api_client.get(
            "/api/v1/me",
            headers={"Authorization": "Bearer invalid-token"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "invalid_authentication")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "unknown-hanko-id"})
    def test_unlinked_hanko_session_is_rejected(self, _validate):
        response = self.api_client.get(
            "/api/v1/me",
            headers={"Authorization": "Bearer valid-token"},
        )

        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.json()["error"]["code"], "unlinked_identity")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_fleets_and_cars_are_scoped_to_authenticated_user(self, _validate):
        response = self.api_client.get(
            "/api/v1/fleets",
            headers={"Authorization": "Bearer valid-token"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["id"], str(self.fleet.pk))

        cars = self.api_client.get(
            f"/api/v1/fleets/{self.fleet.pk}/cars",
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(cars.status_code, 200)
        self.assertEqual(cars.json()[0]["id"], str(self.car.pk))

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_session_cookie_authenticates_the_api(self, _validate):
        response = self.api_client.get("/api/v1/me", cookies={"hanko_session_token": "valid-token"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["username"], "api-user")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    @patch("api.rate_limit.REQUESTS_PER_WINDOW", 0)
    def test_rate_limit_returns_429(self, _validate):
        response = self.api_client.get("/api/v1/me", headers={"Authorization": "Bearer valid-token"})

        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()["error"]["code"], "rate_limited")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_rate_limit_fails_closed_when_cache_is_unavailable(self, _validate):
        with patch("api.rate_limit.caches") as cache_registry:
            cache_registry.__getitem__.side_effect = RuntimeError("redis down")
            response = self.api_client.get("/api/v1/me", headers={"Authorization": "Bearer valid-token"})

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "rate_limit_unavailable")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_unknown_fleet_is_not_disclosed(self, _validate):
        response = self.api_client.get(
            "/api/v1/fleets/00000000-0000-0000-0000-000000000000/cars",
            headers={"Authorization": "Bearer valid-token"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["error"]["code"], "fleet_not_found")
