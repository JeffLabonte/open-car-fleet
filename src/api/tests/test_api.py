from datetime import timedelta
from unittest.mock import patch

from django.test import TransactionTestCase
from django.utils import timezone
from fastapi.testclient import TestClient

from api.main import app
from shop.auth import HankoAuthenticationError
from shop.models.attachment import Attachment
from shop.models.car import Car
from shop.models.fleet import Fleet, FleetInvitation, FleetMembership
from shop.models.inspection import Inspection
from shop.models.job import WorkJob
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
            is_mechanic=True,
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

    def test_openapi_contract_exposes_versioned_resources_and_error_envelope(self):
        schema = app.openapi()

        self.assertEqual(schema["info"]["title"], "Open Car Fleet API")
        self.assertEqual(schema["info"]["version"], "1.0.0")
        paths = schema["paths"]
        for path in (
            "/health/live",
            "/health/ready",
            "/api/v1/me",
            "/api/v1/fleets/{fleet_id}/cars",
            "/api/v1/cars/{car_id}/work-jobs",
            "/api/v1/cars/{car_id}/reports",
            "/api/v1/cars/{car_id}/inspections",
            "/api/v1/cars/{car_id}/documents",
            "/api/v1/attachments/staged",
        ):
            self.assertIn(path, paths)

        error_schema = schema["components"]["schemas"]["ErrorResponse"]
        self.assertEqual(
            error_schema["properties"]["error"]["$ref"],
            "#/components/schemas/APIError",
        )
        self.assertEqual(
            paths["/api/v1/me"]["get"]["responses"]["401"]["content"]["application/json"]["schema"]["$ref"],
            "#/components/schemas/ErrorResponse",
        )

    def test_readiness_reports_database_health(self):
        response = self.api_client.get("/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})

    @patch("api.main.caches")
    def test_readiness_fails_closed_when_cache_is_unavailable(self, caches):
        caches.__getitem__.return_value.set.side_effect = ConnectionError("cache down")

        response = self.api_client.get("/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["error"]["code"], "cache_unavailable")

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
    def test_cookie_authenticated_writes_require_csrf(self, _validate):
        response = self.api_client.patch(
            "/api/v1/me",
            cookies={"hanko_session_token": "valid-token"},
            json={"display_name": "Unsafe"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "csrf_failed")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_profile_update_and_onboarding_preserve_form_validation(self, _validate):
        response = self.api_client.patch(
            "/api/v1/me",
            json={"display_name": "API Driver", "phone_number": "555-0100"},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["display_name"], "API Driver")

        self.user.onboarding_completed = False
        self.user.save(update_fields=["onboarding_completed"])
        response = self.api_client.post(
            "/api/v1/me/onboarding",
            json={"first_name": "Ada", "last_name": "Lovelace", "is_mechanic": True},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["onboarding_completed"])
        self.assertEqual(response.json()["first_name"], "Ada")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_invitation_role_management_and_expiry(self, _validate):
        invited = ShopUser.objects.create_user(
            username="invited", email="invited@example.com", hanko_id="invited-hanko-id"
        )
        response = self.api_client.post(
            f"/api/v1/fleets/{self.fleet.pk}/invitations",
            json={"invited_email": invited.email, "role": "mechanic", "expires_in_days": 2},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 201)
        invitation = FleetInvitation.objects.get(fleet=self.fleet, invited_email=invited.email)

        response = self.api_client.get(
            f"/api/v1/fleets/{self.fleet.pk}/members",
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["role"], "owner")

        invitation.expires_at = timezone.now() - timedelta(minutes=1)
        invitation.save(update_fields=["expires_at"])
        with patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "invited-hanko-id"}):
            response = self.api_client.post(
                f"/api/v1/fleet-invitations/{invitation.token}/accept",
                headers={"Authorization": "Bearer invited-token"},
            )
        self.assertEqual(response.status_code, 410)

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

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_fleet_and_car_detail_endpoints(self, _validate):
        fleet_response = self.api_client.get(
            f"/api/v1/fleets/{self.fleet.pk}",
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(fleet_response.status_code, 200)
        self.assertEqual(fleet_response.json()["id"], str(self.fleet.pk))

        car_response = self.api_client.get(
            f"/api/v1/cars/{self.car.pk}",
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(car_response.status_code, 200)
        self.assertEqual(car_response.json()["id"], str(self.car.pk))

        for path, code in (
            ("/api/v1/fleets/00000000-0000-0000-0000-000000000000", "fleet_not_found"),
            ("/api/v1/cars/00000000-0000-0000-0000-000000000000", "car_not_found"),
        ):
            response = self.api_client.get(path, headers={"Authorization": "Bearer valid-token"})
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["error"]["code"], code)

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_write_validation_and_missing_resource_errors(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        invalid_fleet = self.api_client.post("/api/v1/fleets", json={}, headers=headers)
        self.assertEqual(invalid_fleet.status_code, 422)
        self.assertEqual(invalid_fleet.json()["error"]["code"], "validation_error")

        invalid_car = self.api_client.post(
            f"/api/v1/fleets/{self.fleet.pk}/cars",
            json={"make": ""},
            headers=headers,
        )
        self.assertEqual(invalid_car.status_code, 422)
        self.assertEqual(invalid_car.json()["error"]["code"], "validation_error")

        for method, path, payload, code in (
            ("patch", "/api/v1/fleets/00000000-0000-0000-0000-000000000000", {}, "fleet_not_found"),
            ("patch", "/api/v1/cars/00000000-0000-0000-0000-000000000000", {}, "car_not_found"),
            ("post", "/api/v1/fleets/00000000-0000-0000-0000-000000000000/cars", {}, "fleet_not_found"),
        ):
            response = getattr(self.api_client, method)(path, json=payload, headers=headers)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["error"]["code"], code)

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "viewer-id"})
    def test_viewer_cannot_update_fleet(self, _validate):
        viewer = ShopUser.objects.create_user(
            username="fleet-viewer", email="fleet-viewer@example.com", hanko_id="viewer-id"
        )
        FleetMembership.objects.create(fleet=self.fleet, user=viewer, role=FleetMembership.ROLE_VIEWER)

        response = self.api_client.patch(
            f"/api/v1/fleets/{self.fleet.pk}",
            json={"name": "Nope"},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "forbidden")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "regular-id"})
    def test_non_mechanic_cannot_create_fleet(self, _validate):
        user = ShopUser.objects.create_user(username="regular", email="regular@example.com", hanko_id="regular-id")

        response = self.api_client.post(
            "/api/v1/fleets",
            json={"name": "Nope"},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(user.is_mechanic, False)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "forbidden")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_owner_can_create_and_update_fleet_and_car(self, _validate):
        fleet_response = self.api_client.post(
            "/api/v1/fleets",
            json={"name": "New fleet", "description": "Shared"},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(fleet_response.status_code, 201)
        fleet_id = fleet_response.json()["id"]

        car_response = self.api_client.post(
            f"/api/v1/fleets/{fleet_id}/cars",
            json={"make": "Honda", "model": "Civic", "vin": "1HGCM82633A004352", "year": 2024},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(car_response.status_code, 201)
        car = car_response.json()
        self.assertEqual(car["usual_name"], "Civic 2024")

        update = self.api_client.patch(
            f"/api/v1/cars/{car['id']}",
            json={"license_plate": "ABC123", "usual_name": "Daily"},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(update.status_code, 200)
        self.assertEqual(update.json()["usual_name"], "Daily")

        fleet_update = self.api_client.patch(
            f"/api/v1/fleets/{fleet_id}",
            json={"description": "Updated"},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(fleet_update.status_code, 200)
        self.assertEqual(fleet_update.json()["description"], "Updated")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_update_validation_error(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        fleet_response = self.api_client.patch(
            f"/api/v1/fleets/{self.fleet.pk}",
            json={"name": ""},
            headers=headers,
        )
        self.assertEqual(fleet_response.status_code, 422)
        self.assertEqual(fleet_response.json()["error"]["code"], "validation_error")

        car_response = self.api_client.patch(
            f"/api/v1/cars/{self.car.pk}",
            json={"make": ""},
            headers=headers,
        )
        self.assertEqual(car_response.status_code, 422)
        self.assertEqual(car_response.json()["error"]["code"], "validation_error")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_maintenance_and_document_resources_are_scoped_and_write_through_forms(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        job = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/work-jobs",
            json={"title": "Replace brakes", "required_items": ["pads", "rotors"]},
            headers=headers,
        )
        self.assertEqual(job.status_code, 201)
        self.assertEqual(job.json()["required_items"], ["pads", "rotors"])
        self.assertEqual(WorkJob.objects.get(pk=job.json()["id"]).car_id, self.car.pk)

        document = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/documents",
            json={"title": "Warranty", "content": "Keep receipt"},
            headers=headers,
        )
        self.assertEqual(document.status_code, 201)
        self.assertEqual(document.json()["title"], "Warranty")
        self.assertEqual(self.api_client.get(f"/api/v1/cars/{self.car.pk}/documents", headers=headers).status_code, 200)

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_inspection_create_autosaves_and_finalizes(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        created = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/inspections",
            json={"notes": "Initial walkaround"},
            headers=headers,
        )
        self.assertEqual(created.status_code, 201)
        inspection_id = created.json()["id"]
        self.assertTrue(Inspection.objects.get(pk=inspection_id).is_draft)

        saved = self.api_client.patch(
            f"/api/v1/inspections/{inspection_id}",
            json={"notes": "Autosaved notes"},
            headers=headers,
        )
        self.assertEqual(saved.status_code, 200)
        self.assertEqual(saved.json()["notes"], "Autosaved notes")

        finalized = self.api_client.post(
            f"/api/v1/inspections/{inspection_id}/finalize",
            json={"notes": "Final findings"},
            headers=headers,
        )
        self.assertEqual(finalized.status_code, 200)
        self.assertFalse(finalized.json()["is_draft"])

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_staged_attachment_reuses_validation_and_does_not_publish_media(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        invalid = self.api_client.post(
            "/api/v1/attachments/staged",
            files={"file": ("payload.exe", b"MZnot-an-allowed-upload", "application/octet-stream")},
            headers=headers,
        )
        self.assertEqual(invalid.status_code, 422)

        valid = self.api_client.post(
            "/api/v1/attachments/staged",
            files={"file": ("brakes.pdf", b"%PDF-1.7\n", "application/pdf")},
            headers=headers,
        )
        self.assertEqual(valid.status_code, 201)
        self.assertIsNone(valid.json()["file_url"])

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_viewer_cannot_write_fleet_or_car(self, _validate):
        viewer = ShopUser.objects.create_user(username="viewer", email="viewer@example.com", hanko_id="viewer-id")
        FleetMembership.objects.create(fleet=self.fleet, user=viewer, role=FleetMembership.ROLE_VIEWER)
        with patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "viewer-id"}):
            response = self.api_client.patch(
                f"/api/v1/cars/{self.car.pk}",
                json={"usual_name": "Nope"},
                headers={"Authorization": "Bearer valid-token"},
            )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.json()["error"]["code"], "forbidden")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_work_job_update_and_missing_resource_errors(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        created = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/work-jobs",
            json={"title": "Inspect brakes"},
            headers=headers,
        )
        self.assertEqual(created.status_code, 201)
        job_id = created.json()["id"]

        updated = self.api_client.patch(
            f"/api/v1/work-jobs/{job_id}",
            json={"title": "Replace brakes", "required_items": ["pads", "rotors"]},
            headers=headers,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["required_items"], ["pads", "rotors"])

        for path in (
            "/api/v1/cars/00000000-0000-0000-0000-000000000000/work-jobs",
            "/api/v1/work-jobs/999999",
        ):
            response = (
                self.api_client.get(path, headers=headers)
                if path.endswith("work-jobs")
                else self.api_client.patch(path, json={"title": "Nope"}, headers=headers)
            )
            self.assertEqual(response.status_code, 404)
            self.assertEqual(
                response.json()["error"]["code"],
                "car_not_found" if path.endswith("work-jobs") else "work_job_not_found",
            )

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_report_crud_external_links_and_validation(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        created = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/reports",
            json={
                "job_name": "Brake service",
                "date_done": "2026-12-28",
                "note": "Completed",
                "external_links": ["https://example.com/invoice"],
            },
            headers=headers,
        )
        self.assertEqual(created.status_code, 201)
        report_id = created.json()["id"]
        self.assertEqual(created.json()["attachments"][0]["url"], "https://example.com/invoice")

        reports = self.api_client.get(f"/api/v1/cars/{self.car.pk}/reports", headers=headers)
        self.assertEqual(reports.status_code, 200)
        self.assertEqual(reports.json()[0]["id"], report_id)

        updated = self.api_client.patch(
            f"/api/v1/reports/{report_id}",
            json={"job_name": "Brake service (warranty)", "date_done": "2026-12-29"},
            headers=headers,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["job_name"], "Brake service (warranty)")

        invalid = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/reports",
            json={"job_name": "Bad link", "date_done": "2026-12-29", "external_links": ["javascript:alert(1)"]},
            headers=headers,
        )
        self.assertEqual(invalid.status_code, 422)
        self.assertEqual(invalid.json()["error"]["code"], "validation_error")

        missing = self.api_client.patch(
            "/api/v1/reports/999999", json={"job_name": "Nope", "date_done": "2026-12-29"}, headers=headers
        )
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"]["code"], "report_not_found")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_inspection_failure_modes_and_delete(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        created = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/inspections", json={"notes": "Draft"}, headers=headers
        )
        inspection_id = created.json()["id"]
        finalized = self.api_client.post(f"/api/v1/inspections/{inspection_id}/finalize", json={}, headers=headers)
        self.assertEqual(finalized.status_code, 200)
        self.assertFalse(finalized.json()["is_draft"])

        again = self.api_client.post(f"/api/v1/inspections/{inspection_id}/finalize", json={}, headers=headers)
        self.assertEqual(again.status_code, 200)
        locked_update = self.api_client.patch(
            f"/api/v1/inspections/{inspection_id}", json={"notes": "Nope"}, headers=headers
        )
        self.assertEqual(locked_update.status_code, 409)
        self.assertEqual(locked_update.json()["error"]["code"], "inspection_finalized")
        locked_delete = self.api_client.delete(f"/api/v1/inspections/{inspection_id}", headers=headers)
        self.assertEqual(locked_delete.status_code, 409)

        draft = self.api_client.post(f"/api/v1/cars/{self.car.pk}/inspections", json={}, headers=headers)
        self.assertEqual(
            self.api_client.delete(f"/api/v1/inspections/{draft.json()['id']}", headers=headers).status_code, 204
        )
        missing = self.api_client.delete("/api/v1/inspections/999999", headers=headers)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"]["code"], "inspection_not_found")

    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_document_crud_and_staged_attachment_publish(self, _validate):
        headers = {"Authorization": "Bearer valid-token"}
        staged = self.api_client.post(
            "/api/v1/attachments/staged",
            files={"file": ("manual.pdf", b"%PDF-1.7\n", "application/pdf")},
            headers=headers,
        )
        self.assertEqual(staged.status_code, 201)
        attachment_id = staged.json()["id"]

        created = self.api_client.post(
            f"/api/v1/cars/{self.car.pk}/documents",
            json={"title": "Manual", "content": "Read this", "staged_attachment_ids": [attachment_id]},
            headers=headers,
        )
        self.assertEqual(created.status_code, 201)
        document_id = created.json()["id"]
        self.assertIsNotNone(created.json()["attachments"][0]["file_url"])
        self.assertFalse(Attachment.objects.get(pk=attachment_id).content_type_id is None)

        updated = self.api_client.patch(
            f"/api/v1/documents/{document_id}",
            json={"title": "Updated manual", "content": "New content"},
            headers=headers,
        )
        self.assertEqual(updated.status_code, 200)
        self.assertEqual(updated.json()["title"], "Updated manual")
        self.assertEqual(self.api_client.get(f"/api/v1/cars/{self.car.pk}/documents", headers=headers).status_code, 200)
        self.assertEqual(self.api_client.delete(f"/api/v1/documents/{document_id}", headers=headers).status_code, 204)
        missing = self.api_client.delete("/api/v1/documents/999999", headers=headers)
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(missing.json()["error"]["code"], "document_not_found")

    @patch("api.main.ATTACHMENT_USER_STAGED_QUOTA_BYTES", 1)
    @patch("api.auth.fetch_hanko_userinfo", return_value={"hanko_id": "api-hanko-id"})
    def test_staged_attachment_quota_failure(self, _validate):
        response = self.api_client.post(
            "/api/v1/attachments/staged",
            files={"file": ("large.pdf", b"%PDF-1.7\n", "application/pdf")},
            headers={"Authorization": "Bearer valid-token"},
        )
        self.assertEqual(response.status_code, 413)
        self.assertEqual(response.json()["error"]["code"], "attachment_quota_exceeded")
