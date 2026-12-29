from __future__ import annotations

import os

import django
from django.core.exceptions import PermissionDenied
from django.db import connection
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings.settings")
django.setup()

from api.auth import CurrentUser  # noqa: E402
from api.rate_limit import enforce_rate_limit  # noqa: E402
from api.schemas import CarResponse, ErrorResponse, FleetResponse, UserResponse  # noqa: E402
from shop.models.car import Car  # noqa: E402
from shop.models.fleet import Fleet  # noqa: E402
from shop.services.authorization import cars_for_user, fleets_for_user  # noqa: E402

app = FastAPI(
    title="Open Car Fleet API",
    version="1.0.0",
    description="Versioned API boundary for the incremental Django-to-FastAPI migration.",
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)

allowed_origins = [item.strip() for item in os.getenv("API_ALLOWED_ORIGINS", "").split(",") if item.strip()]
if allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRFToken"],
    )


@app.exception_handler(HTTPException)
async def http_error_handler(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "request_error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": detail})


@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={"error": {"code": "validation_error", "message": "The request did not pass validation."}},
    )


@app.exception_handler(PermissionDenied)
async def permission_error_handler(request: Request, exc: PermissionDenied) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_403_FORBIDDEN,
        content={"error": {"code": "forbidden", "message": "You do not have permission for this resource."}},
    )


@app.get("/health/live", tags=["health"])
def liveness() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"])
def readiness() -> dict[str, str]:
    try:
        connection.ensure_connection()
        connection.close()
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "database_unavailable", "message": "The database is not ready."},
        ) from exc
    return {"status": "ready"}


@app.get("/api/v1/me", response_model=UserResponse, dependencies=[Depends(enforce_rate_limit)], tags=["identity"])
def me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@app.get(
    "/api/v1/fleets",
    response_model=list[FleetResponse],
    dependencies=[Depends(enforce_rate_limit)],
    tags=["fleets"],
)
def fleets(user: CurrentUser) -> list[Fleet]:
    return list(fleets_for_user(user).order_by("name"))


@app.get(
    "/api/v1/fleets/{fleet_id}/cars",
    response_model=list[CarResponse],
    dependencies=[Depends(enforce_rate_limit)],
    tags=["cars"],
)
def fleet_cars(fleet_id: str, user: CurrentUser) -> list[Car]:
    fleet = fleets_for_user(user).filter(pk=fleet_id).first()
    if fleet is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "fleet_not_found", "message": "Fleet not found."},
        )
    return list(cars_for_user(user).filter(fleet=fleet).order_by("usual_name"))
