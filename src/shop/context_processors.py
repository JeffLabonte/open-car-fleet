from django.conf import settings
from django.http import HttpRequest
from django.utils.translation import get_language

from shop.theme import get_theme_from_request
from shop.view_helpers import get_selected_fleet_for_user, user_fleets_queryset


def theme(request: HttpRequest) -> dict:
    return {"theme": get_theme_from_request(request)}


def language_info(request: HttpRequest) -> dict:
    """Provide language information to all templates."""
    return {
        "LANGUAGE_CODE": getattr(request, "LANGUAGE_CODE", None) or get_language() or settings.LANGUAGE_CODE,
        "LANGUAGES": settings.LANGUAGES,
    }


def fleet_navigation(request: HttpRequest) -> dict:
    user = getattr(request, "user", None)
    if not user or not getattr(user, "is_authenticated", False) or not getattr(user, "is_mechanic", False):
        return {"fleet_switcher_fleets": [], "selected_fleet": None}

    return {
        "fleet_switcher_fleets": user_fleets_queryset(user).order_by("name"),
        "selected_fleet": get_selected_fleet_for_user(request),
    }
