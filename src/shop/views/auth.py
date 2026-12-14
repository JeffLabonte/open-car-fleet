import json
from typing import Any, cast

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import logout
from django.http import Http404, HttpRequest, HttpResponse, JsonResponse
from django.middleware.csrf import get_token
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST
from django_ratelimit.decorators import ratelimit

from shop.auth import HankoAuthenticationError, complete_hanko_login, fetch_hanko_userinfo
from shop.forms.profile import ShopUserProfileForm
from shop.middleware import hanko_login_required
from shop.theme import get_theme_from_request, normalize_theme


def safe_next_url(
    request: HttpRequest,
    default: str = "/",
    candidate: str | None = None,
) -> str:
    """Return a local, scheme-safe redirect target, else the default.

    By default the candidate is read from the ``next`` query parameter. Pass
    ``candidate`` to validate a value from another source (e.g. the POST body).
    """
    next_candidate = candidate if candidate is not None else request.GET.get("next", default) or default
    if url_has_allowed_host_and_scheme(
        next_candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_candidate
    return default


def login_view(request: HttpRequest) -> HttpResponse:
    # Always seed a CSRF cookie for the active session so POST-based logout
    # requests from trusted origins can validate even when this page redirects a
    # signed-in user away from the login form.
    get_token(request)

    if request.user.is_authenticated:
        return redirect(reverse("shop-index"))

    # One-time logout marker prevents stale query params from re-triggering
    # frontend logout behavior after users sign back in.
    logged_out = bool(request.session.pop("logged_out", False))

    return render(
        request,
        "shop/login.html",
        {
            "title": _("Login"),
            "subtitle": _("Authenticate with Hanko to continue"),
            "hanko_api_url": getattr(settings, "HANKO_API_URL", ""),
            "next_url": safe_next_url(request),
            "logged_out": logged_out,
            "theme": get_theme_from_request(request),
        },
    )


@hanko_login_required
def profile_view(request: HttpRequest) -> HttpResponse:
    user = request.user
    if request.method == "POST":
        form = ShopUserProfileForm(request.POST, instance=user)
        if form.is_valid():
            form.save()
            messages.success(request, _("Profile updated."))
            return redirect(reverse("shop-profile"))
    else:
        form = ShopUserProfileForm(instance=user)

    return render(
        request,
        "shop/profile.html",
        {
            "title": _("Profile"),
            "subtitle": _("Manage your account and preferences"),
            "form": form,
            "hanko_api_url": getattr(settings, "HANKO_API_URL", ""),
        },
    )


def theme_view(request: HttpRequest, theme: str) -> HttpResponse:
    normalized_theme = normalize_theme(theme)

    response = redirect(safe_next_url(request, default=reverse("shop-index")))
    response.set_cookie("theme", normalized_theme, max_age=60 * 60 * 24 * 365, httponly=False, samesite="Lax")
    response.cookies["theme"]["max-age"] = "31536000"
    return response


@require_POST
def set_test_session(request: HttpRequest) -> HttpResponse:
    """DEBUG-only helper that signs a user in by email for Selenium suites.

    The session is created without a Hanko session token, so the
    authentication middleware skips Hanko revalidation for these browser
    sessions. The endpoint is disabled entirely outside DEBUG mode.

    Sensitive data (email) is read from the POST body rather than the query
    string so it is not exposed in URLs or server logs.
    """
    if not getattr(settings, "DEBUG", False):
        raise Http404(_("Not found."))

    email = (request.POST.get("email") or "").strip().lower()
    if not email or "@" not in email or len(email) > 254:
        return JsonResponse({"ok": False, "error": "A valid email is required."}, status=400)

    user = complete_hanko_login(
        request,
        {
            "id": f"e2e-{email}",
            "email": email,
            "name": email.split("@")[0],
            "provider": "local",
        },
    )
    if not user.onboarding_completed or not user.is_mechanic:
        user.onboarding_completed = True
        user.is_mechanic = True
        user.save(update_fields=["onboarding_completed", "is_mechanic"])
    next_url = (request.POST.get("next") or "").strip()
    return redirect(safe_next_url(request, default=reverse("shop-index"), candidate=next_url))


@ratelimit(key="ip", rate="10/m", method="POST")
def hanko_callback(request: HttpRequest) -> JsonResponse:
    if request.method != "POST":
        return JsonResponse({"ok": False, "error": "Method not allowed"}, status=405)

    raw_payload: Any
    try:
        raw_payload = json.loads(request.body.decode("utf-8")) if request.body else {}
    except json.JSONDecodeError:
        raw_payload = {}

    payload: dict[str, Any] = cast(dict[str, Any], raw_payload) if isinstance(raw_payload, dict) else {}
    raw_session_token = payload.get("session_token")
    session_token = raw_session_token.strip() if isinstance(raw_session_token, str) else ""

    if not payload:
        return JsonResponse({"ok": False, "error": "Missing user payload"}, status=400)
    if not session_token:
        return JsonResponse({"ok": False, "error": "Missing session token"}, status=400)

    # Carry the validated local ``next`` target through the login flow. The
    # value may come from the POST body (sent by login.js) or the query string.
    next_candidate = payload.get("next")
    if not isinstance(next_candidate, str):
        next_candidate = request.GET.get("next")
    safe_next = safe_next_url(request, default=reverse("shop-index"), candidate=next_candidate)

    try:
        user_data = fetch_hanko_userinfo(session_token)
        user = complete_hanko_login(request, user_data)
    except HankoAuthenticationError:
        return JsonResponse({"ok": False, "error": "Invalid Hanko session"}, status=401)

    request.session["hanko_session_token"] = session_token
    request.session.save()

    response_payload = {
        "ok": True,
        "user": {
            "id": user.pk,
            "username": user.username,
            "email": user.email,
            "display_name": user.display_name or user.username,
        },
    }
    if not getattr(user, "onboarding_completed", False):
        # Remember the original destination so onboarding can return to it.
        request.session["post_onboarding_redirect"] = safe_next
        request.session.save()
        from urllib.parse import urlencode

        response_payload["redirect_url"] = f"{reverse('shop-welcome')}?{urlencode({'next': safe_next})}"
    return JsonResponse(response_payload)


def logout_view(request: HttpRequest) -> HttpResponse:
    if request.method == "POST":
        logout(request)
        request.session["logged_out"] = True
        messages.success(request, _("Logged out successfully."))
    return redirect(reverse("shop-login"))
