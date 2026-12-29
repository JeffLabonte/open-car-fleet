import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import caches
from django.db import IntegrityError, close_old_connections, connection, transaction
from django.test import TransactionTestCase
from django.utils import timezone
from fastapi.testclient import TestClient
from starlette.requests import Request

from api.main import app, protect_telemetry_responses
from shop.models.car import Car
from shop.models.fleet import Fleet, FleetMembership
from shop.models.telemetry import DeviceToken, TelemetryPoint, TelemetryTrip
from shop.models.user import ShopUser
from shop.services.telemetry import (
    TelemetryError,
    append_points,
    create_device_token,
    token_digest,
    upsert_trip,
    visible_trip,
)


class TelemetryTests(TransactionTestCase):
    def setUp(self):
        caches["ratelimit"].clear()
        self.client = TestClient(app)
        self.user = ShopUser.objects.create_user(username="driver", hanko_id="driver-hanko")
        self.fleet = Fleet.objects.create(name="Telemetry", created_by=self.user)
        self.membership = FleetMembership.objects.create(
            user=self.user, fleet=self.fleet, role=FleetMembership.ROLE_OWNER
        )
        self.car = Car.objects.create(
            fleet=self.fleet, make="Ford", model="Focus", vin="1HGCM82633A004352", mileage=12345
        )
        self.device, self.token = create_device_token(self.user, "Phone")
        self.headers = {"Authorization": f"Bearer {self.token}"}
        self.client_id = uuid4()
        self.url = f"/api/v1/telemetry/trips/{self.client_id}"
        self.start = timezone.now() - timedelta(days=90)
        self.payload = {"vin": self.car.vin, "started_at": self.start.isoformat()}
        self.point = {"seq": 0, "recorded_at": self.start.isoformat(), "latitude": 45.5, "longitude": -73.6}

    def put(self, payload=None):
        return self.client.put(self.url, json=payload or self.payload, headers=self.headers)

    def points(self, points):
        return self.client.post(self.url + "/points", json={"points": points}, headers=self.headers)

    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json(), {"error": {"code": code, "message": response.json()["error"]["message"]}})
        self.assertEqual(response.headers["cache-control"], "no-store")

    @patch("api.auth.fetch_hanko_userinfo")
    def test_device_auth_is_separate_from_hanko(self, hanko):
        url = f"/api/v1/telemetry/vehicles/{self.car.vin}"
        for auth in ("", "Basic invalid", "Bearer invalid", "Bearer ocfd_invalid", f"Bearer {self.token} extra"):
            self.assert_error(self.client.get(url, headers={"Authorization": auth}), 401, "invalid_authentication")
        response = self.client.get(url, headers=self.headers)
        self.assertEqual(
            response.json(), {"car_id": str(self.car.pk), "vin": self.car.vin, "usual_name": self.car.usual_name}
        )
        hanko.assert_not_called()
        self.assertEqual(self.client.get(url).headers["www-authenticate"], "Bearer")
        self.assertNotEqual(self.device.digest, self.token)
        self.assertEqual(self.device.digest, token_digest(self.token))
        self.assertEqual(self.client.get("/api/v1/me", headers=self.headers).status_code, 401)
        self.assert_error(
            self.client.get("/api/v1/me/device-tokens", headers=self.headers), 401, "invalid_authentication"
        )
        hanko.assert_not_called()

    def test_revoked_and_inactive_tokens_fail(self):
        self.device.revoked_at = timezone.now()
        self.device.save()
        self.assert_error(self.put(), 401, "invalid_authentication")
        self.device.revoked_at = None
        self.device.save()
        self.user.is_active = False
        self.user.save()
        self.assert_error(self.put(), 401, "invalid_authentication")

    def test_vin_scoping_roles_and_membership_removal(self):
        for role in (FleetMembership.ROLE_OWNER, FleetMembership.ROLE_ADMIN, FleetMembership.ROLE_MECHANIC):
            self.membership.role = role
            self.membership.save()
            self.assertEqual(self.put().status_code, 200)
        self.membership.role = FleetMembership.ROLE_VIEWER
        self.membership.save()
        self.assert_error(
            self.client.get(f"/api/v1/telemetry/vehicles/{self.car.vin}", headers=self.headers),
            403,
            "forbidden",
        )
        self.assert_error(self.put(), 403, "forbidden")
        self.assert_error(self.points([self.point]), 403, "forbidden")
        self.membership.delete()
        self.assert_error(self.put(), 404, "vin_not_found")
        response = self.client.get(f"/api/v1/telemetry/vehicles/{self.car.vin}", headers=self.headers)
        unknown = self.client.get("/api/v1/telemetry/vehicles/1HGCM82633A004353", headers=self.headers)
        self.assertEqual(response.json(), unknown.json())
        self.assertEqual(response.status_code, 404)

    def test_trip_upsert_preserves_omitted_null_and_zero_values(self):
        response = self.put(
            {**self.payload, "obd_distance_km": 10, "ended_at": (self.start + timedelta(hours=1)).isoformat()}
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"trip_id": str(TelemetryTrip.objects.get().pk), "car_id": str(self.car.pk)})
        repeated = self.put({**self.payload, "gps_distance_km": 0, "obd_distance_km": None})
        self.assertEqual(response.json(), repeated.json())
        trip = TelemetryTrip.objects.get()
        self.assertEqual(trip.obd_distance_km, 10)
        self.assertEqual(trip.gps_distance_km, 0)
        self.assertIsNotNone(trip.ended_at)
        self.car.refresh_from_db()
        self.assertEqual(self.car.mileage, 12345)

    def test_vin_mismatch_and_original_binding_after_car_edit(self):
        self.put()
        self.assert_error(self.put({**self.payload, "vin": "1HGCM82633A004353"}), 409, "vin_mismatch")
        self.car.vin = "1HGCM82633A004353"
        self.car.save()
        self.assertEqual(self.put().status_code, 200)
        self.assert_error(self.put({**self.payload, "vin": self.car.vin}), 409, "vin_mismatch")
        self.assertEqual(TelemetryTrip.objects.get().vin, self.payload["vin"])

    def test_inaccessible_client_id_does_not_disclose_mismatch(self):
        self.put()
        other = ShopUser.objects.create_user(username="other")
        _, token = create_device_token(other, "Other phone")
        response = self.client.put(
            self.url, json={**self.payload, "vin": "1HGCM82633A004353"}, headers={"Authorization": f"Bearer {token}"}
        )
        self.assert_error(response, 404, "vin_not_found")

    def test_missing_trip_is_retryable(self):
        self.assert_error(self.points([self.point]), 404, "trip_not_found")
        self.put()
        self.assertEqual(self.points([self.point]).status_code, 200)

    def test_visible_trip_can_read_without_a_lock(self):
        self.put()
        self.assertEqual(visible_trip(self.user, self.client_id).pk, TelemetryTrip.objects.get().pk)

    def test_points_deduplication_and_measurements(self):
        self.put()
        point = {
            **self.point,
            "accuracy_m": 0,
            "altitude_m": -5,
            "bearing_deg": 0,
            "gps_speed_kmh": 0,
            "obd_speed_kmh": 42.5,
            "rpm": 1500,
            "fuel_level_pct": 100,
            "coolant_temp_c": -20,
            "fuel_rate_lph": 0,
        }
        self.assertEqual(self.points([point, point]).json(), {"accepted": 1, "duplicates": 1})
        self.assertEqual(
            self.points([{**point, "latitude": 0}, {**point, "seq": 1}]).json(), {"accepted": 1, "duplicates": 1}
        )
        stored = TelemetryPoint.objects.get(seq=0)
        for field in (
            "latitude",
            "accuracy_m",
            "altitude_m",
            "bearing_deg",
            "gps_speed_kmh",
            "obd_speed_kmh",
            "rpm",
            "fuel_level_pct",
            "coolant_temp_c",
            "fuel_rate_lph",
        ):
            self.assertEqual(getattr(stored, field), point[field])
        self.assertEqual(self.points([]).json(), {"accepted": 0, "duplicates": 0})

    def test_batch_limit_and_atomic_validation(self):
        self.put()
        points = [{**self.point, "seq": seq} for seq in range(500)]
        self.assertEqual(self.points(points).json(), {"accepted": 500, "duplicates": 0})
        self.assert_error(self.points(points + [{**self.point, "seq": 500}]), 422, "validation_error")
        self.assert_error(
            self.points([{**self.point, "seq": 501}, {**self.point, "latitude": 91}]), 422, "validation_error"
        )
        self.assertEqual(TelemetryPoint.objects.count(), 500)

    def test_permanent_invalid_data_returns_422(self):
        for values in (
            {"vin": ""},
            {"vin": "IOQ123456789"},
            {"started_at": "2026-01-01T00:00:00"},
            {"started_at": 1000},
            {"obd_distance_km": -1},
            {"ended_at": (self.start - timedelta(seconds=1)).isoformat()},
        ):
            with self.subTest(values=values):
                self.assert_error(self.put({**self.payload, **values}), 422, "validation_error")
        self.put()
        for values in (
            {"seq": -1},
            {"seq": True},
            {"seq": 9223372036854775808},
            {"longitude": 181},
            {"latitude": -91},
            {"accuracy_m": -1},
            {"bearing_deg": 360},
            {"gps_speed_kmh": -1},
            {"obd_speed_kmh": -1},
            {"rpm": -1},
            {"fuel_level_pct": 101},
            {"fuel_rate_lph": -1},
            {"recorded_at": "2026-01-01"},
            {"latitude": "45.5"},
        ):
            with self.subTest(values=values):
                self.assert_error(self.points([{**self.point, **values}]), 422, "validation_error")
        response = self.client.put("/api/v1/telemetry/trips/not-a-uuid", json=self.payload, headers=self.headers)
        self.assert_error(response, 422, "validation_error")
        response = self.client.post(
            self.url + "/points",
            content='{"points":[{"latitude":NaN}]}',
            headers={**self.headers, "Content-Type": "application/json"},
        )
        self.assert_error(response, 422, "validation_error")

    def test_stored_time_conflict_is_retryable_not_422(self):
        self.put({**self.payload, "ended_at": (self.start + timedelta(seconds=1)).isoformat()})
        self.assert_error(
            self.put({**self.payload, "started_at": (self.start + timedelta(hours=1)).isoformat()}),
            409,
            "trip_state_conflict",
        )
        self.assertEqual(
            self.put(
                {
                    **self.payload,
                    "started_at": (self.start + timedelta(hours=1)).isoformat(),
                    "ended_at": (self.start + timedelta(hours=2)).isoformat(),
                }
            ).status_code,
            200,
        )

    def test_timezone_offsets_normalize_to_utc(self):
        response = self.put({**self.payload, "started_at": "2026-01-01T01:00:00+01:00"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(TelemetryTrip.objects.get().started_at.isoformat(), "2026-01-01T00:00:00+00:00")

    def test_backlog_rate_limit_is_per_device(self):
        url = f"/api/v1/telemetry/vehicles/{self.car.vin}"
        for _ in range(120):
            self.assertEqual(self.client.get(url, headers=self.headers).status_code, 200)
        response = self.client.get(url, headers=self.headers)
        self.assert_error(response, 429, "rate_limited")
        self.assertEqual(response.headers["retry-after"], "60")
        _, token = create_device_token(self.user, "Second phone")
        self.assertEqual(self.client.get(url, headers={"Authorization": f"Bearer {token}"}).status_code, 200)

    @patch("api.telemetry.caches")
    def test_rate_limit_fails_closed(self, cache):
        cache.__getitem__.return_value.add.side_effect = ConnectionError("Unavailable")
        self.assert_error(self.put(), 503, "rate_limit_unavailable")
        self.assertFalse(TelemetryTrip.objects.exists())

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "driver-hanko"})
    def test_blank_device_label_is_rejected(self, _hanko):
        response = self.client.post(
            "/api/v1/me/device-tokens",
            json={"label": "   "},
            headers={"Authorization": "Bearer hanko"},
        )
        self.assert_error(response, 422, "validation_error")

    @patch("api.telemetry.upsert_trip", side_effect=RuntimeError("secret token and coordinates"))
    def test_unexpected_failure_is_sanitized_and_retryable(self, _upsert):
        with self.assertLogs("api.main", level="ERROR") as logs:
            self.assert_error(self.put(), 503, "telemetry_unavailable")
        self.assertNotIn("secret token and coordinates", " ".join(logs.output))

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "driver-hanko"})
    def test_web_token_management_is_user_scoped_and_requires_csrf(self, _hanko):
        web_headers = {"Authorization": "Bearer hanko"}
        response = self.client.post("/api/v1/me/device-tokens", json={"label": "New phone"}, headers=web_headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["token"].startswith("ocfd_"))
        self.assertEqual(response.headers["cache-control"], "no-store")
        other = ShopUser.objects.create_user(username="unrelated")
        other_device, _ = create_device_token(other, "Private")
        listing = self.client.get("/api/v1/me/device-tokens", headers=web_headers).json()
        self.assertTrue(all("token" not in item and "digest" not in item for item in listing))
        self.assertNotIn(other_device.pk, [item["id"] for item in listing])
        self.assert_error(
            self.client.delete(f"/api/v1/me/device-tokens/{other_device.pk}", headers=web_headers),
            404,
            "device_not_found",
        )
        response = self.client.post(
            "/api/v1/me/device-tokens", json={"label": "Unsafe"}, cookies={"hanko_session_token": "hanko"}
        )
        self.assert_error(response, 403, "csrf_failed")
        self.assertEqual(
            self.client.delete(f"/api/v1/me/device-tokens/{self.device.pk}", headers=web_headers).status_code, 204
        )
        self.assert_error(self.put(), 401, "invalid_authentication")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "driver-hanko"})
    def test_scoped_web_reads_and_pagination(self, _hanko):
        self.put()
        self.points([{**self.point, "seq": seq} for seq in range(500)])
        self.points([{**self.point, "seq": 500}])
        trip = TelemetryTrip.objects.get()
        headers = {"Authorization": "Bearer hanko"}
        url = f"/api/v1/cars/{self.car.pk}/trips"
        self.assertEqual(self.client.get(url, headers=headers).json()["recorded_mileage_km"], 12345)
        point_url = f"{url}/{trip.pk}/points"
        first = self.client.get(point_url, headers=headers).json()
        self.assertEqual(len(first["items"]), 500)
        self.assertEqual(first["next_after_seq"], 499)
        last = self.client.get(point_url + "?after_seq=499", headers=headers).json()
        self.assertEqual([item["seq"] for item in last["items"]], [500])
        self.assertIsNone(last["next_after_seq"])
        self.membership.role = FleetMembership.ROLE_VIEWER
        self.membership.save()
        self.assertEqual(self.client.get(point_url, headers=headers).status_code, 200)
        self.membership.delete()
        self.assert_error(self.client.get(point_url, headers=headers), 404, "trip_not_found")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "driver-hanko"})
    def test_scoped_web_reads_reject_unknown_car(self, _hanko):
        response = self.client.get(f"/api/v1/cars/{uuid4()}/trips", headers={"Authorization": "Bearer hanko"})
        self.assert_error(response, 404, "car_not_found")

    def test_non_sensitive_middleware_errors_are_not_sanitized(self):
        request = Request(
            {
                "type": "http",
                "method": "GET",
                "path": "/health/live",
                "headers": [],
                "query_string": b"",
                "scheme": "http",
                "server": ("testserver", 80),
                "client": ("127.0.0.1", 1234),
            }
        )

        async def failing_call_next(_request):
            raise RuntimeError("not telemetry")

        with self.assertRaisesRegex(RuntimeError, "not telemetry"):
            asyncio.run(protect_telemetry_responses(request, failing_call_next))

    def test_database_uniqueness_and_car_deletion(self):
        self.put()
        self.points([self.point])
        trip = TelemetryTrip.objects.get()
        with self.assertRaises(IntegrityError), transaction.atomic():
            TelemetryTrip.objects.create(
                client_trip_id=self.client_id, car=self.car, vin=self.car.vin, started_at=self.start
            )
        with self.assertRaises(IntegrityError), transaction.atomic():
            TelemetryPoint.objects.create(trip=trip, seq=0, recorded_at=self.start, latitude=0, longitude=0)
        self.car.delete()
        self.assertFalse(TelemetryTrip.objects.exists())
        self.assertFalse(TelemetryPoint.objects.exists())
        self.assertTrue(DeviceToken.objects.exists())

    def test_upsert_post_create_collision_hides_inaccessible_vehicle(self):
        other = ShopUser.objects.create_user(username="other")
        other_fleet = Fleet.objects.create(name="Other fleet", created_by=other)
        FleetMembership.objects.create(user=other, fleet=other_fleet, role=FleetMembership.ROLE_OWNER)
        other_car = Car.objects.create(fleet=other_fleet, make="Ford", model="Fiesta", vin="1HGCM82633A004353")
        collision = TelemetryTrip.objects.create(
            client_trip_id=uuid4(), car=other_car, vin=other_car.vin, started_at=self.start
        )
        queryset = type("LockedQuerySet", (), {"get": lambda _self, pk: collision})()
        with (
            patch.object(TelemetryTrip.objects, "get_or_create", return_value=(collision, False)),
            patch.object(TelemetryTrip.objects, "select_for_update", return_value=queryset),
        ):
            with self.assertRaisesRegex(TelemetryError, "Vehicle not found"):
                upsert_trip(self.user, uuid4(), {"vin": self.car.vin, "started_at": self.start})

    def test_upsert_post_create_collision_rejects_vin_mismatch(self):
        second_car = Car.objects.create(fleet=self.fleet, make="Ford", model="Fiesta", vin="1HGCM82633A004353")
        collision = TelemetryTrip.objects.create(
            client_trip_id=uuid4(), car=second_car, vin=second_car.vin, started_at=self.start
        )
        queryset = type("LockedQuerySet", (), {"get": lambda _self, pk: collision})()
        with (
            patch.object(TelemetryTrip.objects, "get_or_create", return_value=(collision, False)),
            patch.object(TelemetryTrip.objects, "select_for_update", return_value=queryset),
        ):
            with self.assertRaisesRegex(TelemetryError, "already bound"):
                upsert_trip(self.user, uuid4(), {"vin": self.car.vin, "started_at": self.start})

    def test_postgresql_concurrent_creation_and_point_counts(self):
        if connection.vendor != "postgresql":
            self.skipTest("Requires PostgreSQL row locking.")

        def create(_):
            close_old_connections()
            try:
                return upsert_trip(self.user, self.client_id, {"vin": self.car.vin, "started_at": self.start}).pk
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            ids = list(pool.map(create, range(2)))
        self.assertEqual(ids[0], ids[1])

        def upload(_):
            close_old_connections()
            try:
                return append_points(self.user, self.client_id, [{**self.point, "recorded_at": self.start}])
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(upload, range(2)))
        self.assertEqual(sorted(results), [(0, 1), (1, 0)])

        def update(field):
            close_old_connections()
            try:
                upsert_trip(self.user, self.client_id, {"vin": self.car.vin, "started_at": self.start, field: 7.5})
            finally:
                close_old_connections()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(update, ["gps_distance_km", "obd_distance_km"]))
        trip = TelemetryTrip.objects.get()
        self.assertEqual(trip.gps_distance_km, 7.5)
        self.assertEqual(trip.obd_distance_km, 7.5)
