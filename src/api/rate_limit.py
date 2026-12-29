from __future__ import annotations

from django.core.cache import caches
from fastapi import HTTPException, Request, status

WINDOW_SECONDS = 60
REQUESTS_PER_WINDOW = 120


def enforce_rate_limit(request: Request) -> None:
    """Apply the shared Django/Redis rate-limit policy to API requests."""
    client_host = request.client.host if request.client else "unknown"
    key = f"api:{client_host}"
    try:
        cache = caches["ratelimit"]
        added = cache.add(key, 1, WINDOW_SECONDS)
        count = 1 if added else cache.incr(key)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "rate_limit_unavailable", "message": "Request protection is temporarily unavailable."},
        ) from exc
    if count > REQUESTS_PER_WINDOW:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "rate_limited", "message": "Too many requests; retry later."},
        )
