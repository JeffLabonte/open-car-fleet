from __future__ import annotations

from typing import Annotated

from django.middleware.csrf import constant_time_compare
from fastapi import Depends, HTTPException, Request, status

from shop.auth import HankoAuthenticationError, fetch_hanko_userinfo
from shop.models.user import ShopUser


def _session_token(request: Request) -> tuple[str, bool]:
    authorization = request.headers.get("authorization", "")
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() == "bearer" and token.strip():
        return token.strip(), False
    cookie_token = request.cookies.get("hanko_session_token", "")
    if cookie_token.strip():
        return cookie_token.strip(), True
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={"code": "missing_authentication", "message": "A Hanko session is required."},
    )


def current_user(request: Request) -> ShopUser:
    """Validate Hanko and bind the external identity to a local active user."""
    try:
        session_token, from_cookie = _session_token(request)
        if session_token.startswith("ocfd_"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"code": "invalid_authentication", "message": "Device tokens are valid only for telemetry."},
            )
        if from_cookie and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            csrf_cookie = request.cookies.get("csrftoken", "")
            csrf_header = request.headers.get("x-csrftoken", "")
            if not csrf_cookie or not csrf_header or not constant_time_compare(csrf_cookie, csrf_header):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail={"code": "csrf_failed", "message": "CSRF validation failed."},
                )
        claims = fetch_hanko_userinfo(session_token)
    except HankoAuthenticationError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "invalid_authentication", "message": str(exc)},
        ) from exc

    user = ShopUser.objects.filter(hanko_id=claims["hanko_id"], is_active=True).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "unlinked_identity", "message": "The Hanko identity is not linked to an active account."},
        )
    return user


CurrentUser = Annotated[ShopUser, Depends(current_user)]
