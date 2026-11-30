from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from car_docs.models import CarDoc
from shop.forms import CarCreateForm
from shop.importers import CSVImporter, ImportContext
from shop.models.attachment import Attachment
from shop.models.car import Car, CarPart
from shop.models.fleet import Fleet, FleetMembership
from shop.models.inspection import Inspection
from shop.models.job import WorkJob
from shop.models.report import Report
from shop.models.user import ShopUser


class CarPartStatusTrackingTests(TestCase):
    def setUp(self) -> None:
        self.fleet = Fleet.objects.create(name="North Fleet")
        self.car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Corolla",
            colour="Blue",
            year=2022,
            vin="1HGBH41JXMN109186",
            license_plate="ABC123",
        )

    def test_part_status_changes_are_recorded_with_timestamps(self):
        part = CarPart.objects.create(
            car=self.car,
            name="Brake pads",
            status=CarPart.STATUS_NEW,
            notes="Initial issue spotted on inspection.",
        )

        self.assertEqual(part.status, CarPart.STATUS_NEW)
        self.assertEqual(part.status_history.count(), 1)

        part.update_status(CarPart.STATUS_ORDERED, note="Ordered replacement set from supplier.")
        part.refresh_from_db()

        self.assertEqual(part.status, CarPart.STATUS_ORDERED)
        self.assertEqual(part.status_history.count(), 2)

        first_event = part.status_history.order_by("changed_at").first()
        second_event = part.status_history.order_by("changed_at").last()

        self.assertEqual(first_event.previous_status, "")
        self.assertEqual(first_event.new_status, CarPart.STATUS_NEW)
        self.assertIsNotNone(first_event.changed_at)

        self.assertEqual(second_event.previous_status, CarPart.STATUS_NEW)
        self.assertEqual(second_event.new_status, CarPart.STATUS_ORDERED)
        self.assertEqual(second_event.note, "Ordered replacement set from supplier.")
        self.assertIsNotNone(second_event.changed_at)

    def test_new_status_choices_ok_and_to_be_replaced_are_valid(self):
        part = CarPart.objects.create(
            car=self.car,
            name="Windshield wipers",
            status=CarPart.STATUS_OK,
            notes="Inspected and in good condition.",
        )

        self.assertEqual(part.status, CarPart.STATUS_OK)
        self.assertEqual(part.status_history.count(), 1)

        part.update_status(CarPart.STATUS_TO_BE_REPLACED, note="Worn, schedule replacement.")
        part.refresh_from_db()

        self.assertEqual(part.status, CarPart.STATUS_TO_BE_REPLACED)
        self.assertEqual(part.status_history.count(), 2)

        latest_event = part.status_history.order_by("changed_at").last()
        self.assertEqual(latest_event.previous_status, CarPart.STATUS_OK)
        self.assertEqual(latest_event.new_status, CarPart.STATUS_TO_BE_REPLACED)
        self.assertEqual(latest_event.note, "Worn, schedule replacement.")


class ColourFieldTests(TestCase):
    def setUp(self) -> None:
        self.user = ShopUser.objects.create_user(
            username="colour-owner",
            email="colour-owner@example.com",
            password="pass1234",
        )
        self.fleet = Fleet.objects.create(name="Colour Fleet", created_by=self.user)
        self.other_fleet = Fleet.objects.create(name="Other Fleet", created_by=self.user)
        FleetMembership.objects.create(
            fleet=self.fleet,
            user=self.user,
            role=FleetMembership.ROLE_OWNER,
        )

    def test_car_persists_colour_field(self):
        car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            colour="Noir",
            vin="JTDKB20U793512346",
        )
        car.refresh_from_db()
        self.assertEqual(car.colour, "Noir")

    def test_car_create_form_includes_colour_field_with_british_label(self):
        self.assertIn("colour", CarCreateForm.base_fields)
        form = CarCreateForm(user=self.user)
        self.assertEqual(form.fields["colour"].label, "Colour")

    def test_importer_reads_colour_key_from_record(self):
        importer = CSVImporter()
        result = importer.import_records(
            Car,
            [
                {
                    "make": "Toyota",
                    "model": "Yaris",
                    "colour": "Blanc",
                    "vin": "JTDKB20U793512347",
                }
            ],
            context=ImportContext(fleet=self.fleet),
        )

        self.assertFalse(result.has_errors)
        self.assertEqual(result.created_count, 1)
        car = Car.objects.get(vin="JTDKB20U793512347")
        self.assertEqual(car.colour, "Blanc")

    def test_blank_usual_name_defaults_to_model_year_and_plate(self):
        car = Car.objects.create(
            fleet=self.fleet,
            make="Honda",
            model="Civic",
            year=2024,
            license_plate="ABC123",
        )
        self.assertEqual(car.usual_name, "Civic 2024 ABC123")

    def test_blank_usual_name_on_update_regenerates_default(self):
        car = Car.objects.create(
            fleet=self.fleet,
            make="Honda",
            model="Civic",
            year=2024,
            license_plate="ABC123",
            usual_name="Commuter",
        )
        car.usual_name = ""
        car.save()
        self.assertEqual(car.usual_name, "Civic 2024 ABC123")

    def test_model_save_rejects_fleet_change(self):
        car = Car.objects.create(fleet=self.fleet, make="Honda", model="Civic")
        car.fleet = self.other_fleet
        with self.assertRaises(ValidationError):
            car.save()

    def test_database_rejects_queryset_fleet_change(self):
        car = Car.objects.create(fleet=self.fleet, make="Honda", model="Civic")
        with self.assertRaises(ValidationError):
            Car.objects.filter(pk=car.pk).update(fleet=self.other_fleet)

    def test_car_list_renders_colour_label_and_value(self):
        self.client.force_login(self.user)
        Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            colour="Noir",
            vin="JTDKB20U793512348",
        )

        response = self.client.get(reverse("shop-car-list"))

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Colour:", response.content)
        self.assertIn(b"Noir", response.content)

    def test_car_detail_renders_colour_label_and_value(self):
        self.client.force_login(self.user)
        car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            colour="Noir",
            vin="JTDKB20U793512349",
        )

        response = self.client.get(reverse("shop-car-detail", args=[car.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertIn(b"<dt>Colour</dt>", response.content)
        self.assertIn(b"Noir", response.content)

    def test_car_detail_prioritizes_primary_records_and_hides_parts_tracker(self):
        self.client.force_login(self.user)
        car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            vin="JTDKB20U793512350",
        )

        response = self.client.get(reverse("shop-car-detail", args=[car.pk]))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn('data-testid="car-summary"', content)
        self.assertIn("Interventions & receipts", content)
        self.assertNotIn("Tracked parts", content)
        self.assertNotIn('id="parts-section"', content)
        self.assertIn('id="inspection-history-section"', content)
        self.assertIn('id="work-jobs-section"', content)
        self.assertIn('id="reports-section"', content)
        self.assertIn('id="related-cars-section"', content)
        self.assertIn('id="work-jobs-section" open', content)
        self.assertIn('id="reports-section" open', content)
        self.assertNotIn('id="inspection-history-section" open', content)

    def test_car_detail_hides_done_and_cancelled_work_jobs_by_default(self):
        self.client.force_login(self.user)
        car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            vin="JTDKB20U793512349",
        )
        WorkJob.objects.create(car=car, title="Open job", status=WorkJob.STATUS_PENDING)
        WorkJob.objects.create(car=car, title="Done job", status=WorkJob.STATUS_DONE)
        WorkJob.objects.create(car=car, title="Cancelled job", status=WorkJob.STATUS_CANCELLED)

        response = self.client.get(reverse("shop-car-detail", args=[car.pk]))

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Open job", content)
        self.assertNotIn("Done job", content)
        self.assertNotIn("Cancelled job", content)
        self.assertIn("Show done/cancelled", content)

    def test_car_detail_show_done_reveals_done_and_cancelled_work_jobs(self):
        self.client.force_login(self.user)
        car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            vin="JTDKB20U793512349",
        )
        WorkJob.objects.create(car=car, title="Open job", status=WorkJob.STATUS_PENDING)
        WorkJob.objects.create(car=car, title="Done job", status=WorkJob.STATUS_DONE)
        WorkJob.objects.create(car=car, title="Cancelled job", status=WorkJob.STATUS_CANCELLED)

        response = self.client.get(reverse("shop-car-detail", args=[car.pk]), data={"show_done": "1"})

        self.assertEqual(response.status_code, 200)
        content = response.content.decode()
        self.assertIn("Open job", content)
        self.assertIn("Done job", content)
        self.assertIn("Cancelled job", content)
        self.assertIn("Hide done/cancelled", content)


class CarActivityTimestampTests(TestCase):
    def setUp(self) -> None:
        self.fleet = Fleet.objects.create(name="Activity Fleet")
        self.car = Car.objects.create(
            fleet=self.fleet,
            make="Toyota",
            model="Yaris",
            vin="JTDKB20U793512351",
        )

    def test_related_activity_updates_car_last_updated_timestamp(self):
        initial_updated_at = self.car.updated_at

        document = CarDoc.objects.create(car=self.car, title="Service history")
        self.car.refresh_from_db()
        self.assertGreaterEqual(self.car.updated_at, document.updated_at)
        self.assertGreater(self.car.updated_at, initial_updated_at)

        work_job = WorkJob.objects.create(car=self.car, title="Replace brake pads")
        self.car.refresh_from_db()
        self.assertGreaterEqual(self.car.updated_at, work_job.created_at)

        report = Report.objects.create(
            car=self.car,
            job_name="Brake service",
            date_done="2026-11-16",
        )
        self.car.refresh_from_db()
        self.assertGreaterEqual(self.car.updated_at, report.created_at)

        inspection = Inspection.objects.create(car=self.car, is_draft=False)
        self.car.refresh_from_db()
        self.assertGreaterEqual(self.car.updated_at, inspection.updated_at)

    def test_file_activity_updates_car_last_updated_timestamp(self):
        document = CarDoc.objects.create(car=self.car, title="Insurance")
        self.car.refresh_from_db()
        before_attachment = self.car.updated_at
        attachment = Attachment.objects.create(
            content_type=ContentType.objects.get_for_model(document),
            object_id=str(document.pk),
            source_type=Attachment.SOURCE_EXTERNAL,
            kind=Attachment.KIND_LINK,
            url="https://example.com/insurance",
            display_name="Insurance policy",
        )

        self.car.refresh_from_db()
        self.assertGreater(self.car.updated_at, before_attachment)

        before_delete = self.car.updated_at
        attachment.delete()
        self.car.refresh_from_db()
        self.assertGreater(self.car.updated_at, before_delete)
