from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase

from shop.models.car import Car
from shop.models.fleet import Fleet, FleetMembership, KnownShop
from shop.models.inspection import Inspection
from shop.models.job import WorkJob
from shop.models.report import Report
from shop.models.user import ShopUser
from shop.services.authorization import cars_for_user
from shop.services.domain import create_car, create_car_doc, create_inspection, create_report, create_work_job


class ApplicationServiceTests(TestCase):
    def setUp(self):
        self.owner = ShopUser.objects.create_user(username="owner", email="owner@example.com")
        self.viewer = ShopUser.objects.create_user(username="viewer", email="viewer@example.com")
        self.fleet = Fleet.objects.create(name="Service fleet", created_by=self.owner)
        FleetMembership.objects.create(
            fleet=self.fleet,
            user=self.owner,
            role=FleetMembership.ROLE_OWNER,
        )
        FleetMembership.objects.create(
            fleet=self.fleet,
            user=self.viewer,
            role=FleetMembership.ROLE_VIEWER,
        )

    def test_authorization_query_is_user_scoped(self):
        car = Car.objects.create(fleet=self.fleet, make="Ford", model="Focus")

        self.assertQuerySetEqual(cars_for_user(self.owner), [car], transform=lambda item: item)
        self.assertQuerySetEqual(
            cars_for_user(ShopUser.objects.create_user(username="other")), [], transform=lambda item: item
        )

    def test_create_car_rejects_viewer_write(self):
        with self.assertRaises(PermissionDenied):
            create_car(self.viewer, self.fleet, make="Ford", model="Focus")

    def test_create_car_normalizes_and_validates_identity(self):
        car = create_car(
            self.owner,
            self.fleet,
            make="Ford",
            model="Focus",
            vin="1hgcm82633a004352",
            license_plate=" ab-123 ",
        )

        self.assertEqual(car.vin, "1HGCM82633A004352")
        self.assertEqual(car.license_plate, "AB-123")

    def test_create_car_rejects_duplicate_vin(self):
        create_car(self.owner, self.fleet, make="Ford", model="Focus", vin="1HGCM82633A004352")

        with self.assertRaises(ValidationError):
            create_car(self.owner, self.fleet, make="Honda", model="Civic", vin="1hgcm82633a004352")

    def test_create_work_job_preserves_assignment_exclusion(self):
        car = Car.objects.create(fleet=self.fleet, make="Ford", model="Focus")
        shop = KnownShop.objects.create(name="Local shop")

        with self.assertRaises(ValidationError):
            create_work_job(self.owner, car, title="Repair", assigned_shop=shop, assigned_to=self.owner)

    def test_create_done_work_job_sets_completion_date(self):
        car = Car.objects.create(fleet=self.fleet, make="Ford", model="Focus")

        job = create_work_job(self.owner, car, title="Repair", status=WorkJob.STATUS_DONE)

        self.assertTrue(job.is_done)
        self.assertIsNotNone(job.done_date)

    def test_create_work_job_clears_completion_date_when_not_done(self):
        car = Car.objects.create(fleet=self.fleet, make="Ford", model="Focus")

        job = create_work_job(
            self.owner,
            car,
            title="Repair",
            status=WorkJob.STATUS_PENDING,
            done_date=self.fleet.created_at.date(),
        )

        self.assertFalse(job.is_done)
        self.assertIsNone(job.done_date)

    def test_create_report_inspection_and_document_are_scoped_and_owned(self):
        car = Car.objects.create(fleet=self.fleet, make="Ford", model="Focus")

        report = create_report(self.owner, car, job_name="Repair", date_done=self.fleet.created_at.date())
        inspection = create_inspection(self.owner, car, notes="No defects")
        document = create_car_doc(self.owner, car, title="Manual", content="Keep dry")

        self.assertIsInstance(report, Report)
        self.assertEqual(inspection.created_by, self.owner)
        self.assertEqual(inspection.car, car)
        self.assertEqual(document.car, car)
        self.assertEqual(Inspection.objects.get(pk=inspection.pk), inspection)
