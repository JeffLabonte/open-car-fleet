from typing import Any

from django.core.exceptions import ValidationError

from shop.models.fleet import Fleet, KnownShop
from shop.permissions import (
    FleetSharingPermissions,
    user_can_edit_fleet_data,  # noqa: F401
    user_can_manage_fleet,  # noqa: F401
    user_can_view_fleet,  # noqa: F401
)
from shop.services.attachments import save_attachments  # noqa: F401
from shop.services.authorization import (
    can_manage_known_shop,
    car_docs_for_user,
    cars_for_user,
    fleets_for_user,
    known_shops_for_user,
)

SELECTED_FLEET_ID_SESSION_KEY = "selected_fleet_id"


def user_cars_queryset(user: Any):
    return cars_for_user(user)


def user_fleets_queryset(user: Any):
    return fleets_for_user(user)


def set_selected_fleet(request: Any, fleet: Fleet) -> None:
    """Store the given fleet as the user's current fleet in the session."""
    request.session[SELECTED_FLEET_ID_SESSION_KEY] = str(fleet.pk)


def get_selected_fleet(request: Any) -> Fleet | None:
    """Return the fleet currently selected in the session, if any.

    The fleet is only returned if the requesting user is authenticated, is a
    member of the fleet, and has permission to edit fleet data (e.g. add cars).
    Invalid, missing, or inaccessible values are ignored.
    """
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return None

    fleet_id = request.session.get(SELECTED_FLEET_ID_SESSION_KEY)
    if not fleet_id:
        return None

    fleet_qs = user_fleets_queryset(user)
    try:
        fleet = fleet_qs.get(pk=fleet_id)
    except (Fleet.DoesNotExist, ValidationError, ValueError, TypeError):
        return None

    if not FleetSharingPermissions(user, fleet).can_edit_fleet_data:
        return None

    return fleet


def get_selected_fleet_for_user(request: Any) -> Fleet | None:
    """Return the selected fleet when the user is an authenticated member."""
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False):
        return None

    fleet_id = request.session.get(SELECTED_FLEET_ID_SESSION_KEY)
    if not fleet_id:
        return None

    try:
        return user_fleets_queryset(user).get(pk=fleet_id)
    except (Fleet.DoesNotExist, ValidationError, ValueError, TypeError):
        return None


def user_car_docs_queryset(user: Any):
    return car_docs_for_user(user)


def user_known_shops_queryset(user: Any):
    """Return unowned directory entries and shops owned by the user."""
    return known_shops_for_user(user)


def user_can_manage_known_shop(user: Any, shop: KnownShop) -> bool:
    return can_manage_known_shop(user, shop)
