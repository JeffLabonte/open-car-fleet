from __future__ import annotations

from typing import Any

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from car_docs.models import CarDoc
from shop.models.car import Car
from shop.models.inspection import Inspection
from shop.models.job import WorkJob
from shop.models.report import Report
from shop.services.authorization import require_car_access, require_fleet_access
from shop.validators import (
    validate_assigned_mechanic,
    validate_license_plate,
    validate_single_assignment,
    validate_vin,
)


def _validate_assignment(assigned_to: Any, assigned_shop: Any) -> None:
    validate_single_assignment(assigned_to, assigned_shop)
    validate_assigned_mechanic(assigned_to)


@transaction.atomic
def create_car(actor: Any, fleet: Any, **values: Any) -> Car:
    """Create a validated car through the shared application boundary."""
    require_fleet_access(actor, fleet, write=True)
    vin = validate_vin(values.pop("vin", None))
    license_plate = validate_license_plate(values.pop("license_plate", ""))
    if vin and Car.objects.filter(vin=vin).exists():
        raise ValidationError({"vin": "A car with this VIN already exists."})
    return Car.objects.create(fleet=fleet, vin=vin, license_plate=license_plate, **values)


@transaction.atomic
def create_work_job(actor: Any, car: Car, **values: Any) -> WorkJob:
    """Create a work job while preserving assignment and fleet scoping."""
    require_car_access(actor, car, write=True)
    _validate_assignment(values.get("assigned_to"), values.get("assigned_shop"))
    status = values.get("status", WorkJob.STATUS_PENDING)
    if status == WorkJob.STATUS_DONE:
        values.setdefault("done_date", timezone.now().date())
    else:
        values["done_date"] = None
    return WorkJob.objects.create(car=car, **values)


@transaction.atomic
def create_report(actor: Any, car: Car, **values: Any) -> Report:
    """Create a maintenance report through the shared application boundary."""
    require_car_access(actor, car, write=True)
    _validate_assignment(values.get("assigned_to"), values.get("assigned_shop"))
    return Report.objects.create(car=car, **values)


@transaction.atomic
def create_inspection(actor: Any, car: Car, *, inspected_at: Any = None, **values: Any) -> Inspection:
    """Create an inspection owned by the authenticated actor."""
    require_car_access(actor, car, write=True)
    return Inspection.objects.create(
        car=car,
        created_by=actor,
        inspected_at=inspected_at or timezone.now(),
        **values,
    )


@transaction.atomic
def create_car_doc(actor: Any, car: Car, *, title: str, content: str = "") -> CarDoc:
    """Create a car document after checking the owning fleet."""
    require_car_access(actor, car, write=True)
    return CarDoc.objects.create(car=car, title=title, content=content)
