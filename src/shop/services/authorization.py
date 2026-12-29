from __future__ import annotations

from typing import Any

from django.core.exceptions import PermissionDenied
from django.db.models import Q, QuerySet

from car_docs.models import CarDoc
from shop.models.car import Car
from shop.models.fleet import Fleet, KnownShop
from shop.permissions import FleetSharingPermissions


def fleets_for_user(user: Any) -> QuerySet[Fleet]:
    """Return only fleets visible to ``user``."""
    return Fleet.objects.filter(members=user).distinct()


def cars_for_user(user: Any) -> QuerySet[Car]:
    """Return only cars in fleets visible to ``user``."""
    return Car.objects.filter(fleet__members=user).distinct()


def car_docs_for_user(user: Any) -> QuerySet[CarDoc]:
    """Return only documents attached to cars visible to ``user``."""
    return CarDoc.objects.filter(car__fleet__members=user).distinct()


def known_shops_for_user(user: Any) -> QuerySet[KnownShop]:
    """Return public directory shops and shops owned by ``user``."""
    return KnownShop.objects.filter(Q(created_by__isnull=True) | Q(created_by=user)).distinct()


def require_fleet_access(user: Any, fleet: Fleet, *, write: bool = False) -> Fleet:
    """Enforce fleet membership before a service performs an operation."""
    permissions = FleetSharingPermissions(user, fleet)
    allowed = permissions.can_edit_fleet_data if write else permissions.can_view_fleet
    if not allowed:
        raise PermissionDenied("The user cannot access this fleet.")
    return fleet


def require_car_access(user: Any, car: Car, *, write: bool = False) -> Car:
    """Enforce fleet access for a car operation."""
    require_fleet_access(user, car.fleet, write=write)
    return car


def can_manage_known_shop(user: Any, shop: KnownShop) -> bool:
    return bool(getattr(user, "is_staff", False) or shop.created_by_id == getattr(user, "pk", None))
