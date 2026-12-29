from __future__ import annotations

import os
from uuid import UUID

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
from api.schemas import CarResponse, CarWrite, ErrorResponse, FleetResponse, FleetWrite, UserResponse  # noqa: E402
from shop.forms.car import CarForm  # noqa: E402
from shop.forms.fleet import FleetForm  # noqa: E402
from shop.models.car import Car  # noqa: E402
from shop.models.fleet import Fleet, FleetMembership  # noqa: E402
from shop.permissions import FleetSharingPermissions  # noqa: E402
from shop.services.authorization import cars_for_user, fleets_for_user, require_car_access, require_fleet_access  # noqa: E402
from shop.services.domain import create_car  # noqa: E402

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
def fleet_cars(fleet_id: UUID, user: CurrentUser) -> list[Car]:
    fleet = fleets_for_user(user).filter(pk=fleet_id).first()
    if fleet is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={"code": "fleet_not_found", "message": "Fleet not found."},
        )
    return list(cars_for_user(user).filter(fleet=fleet).order_by("usual_name"))


def _form_error(form: object) -> HTTPException:
    errors = getattr(form, "errors", {})
    message = (
        "; ".join(f"{field}: {', '.join(str(error) for error in messages)}" for field, messages in errors.items())
        or "The submitted data is invalid."
    )
    return HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={"code": "validation_error", "message": message},
    )


@app.get(
    "/api/v1/fleets/{fleet_id}",
    response_model=FleetResponse,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["fleets"],
)
def fleet_detail(fleet_id: UUID, user: CurrentUser) -> Fleet:
    fleet = fleets_for_user(user).filter(pk=fleet_id).first()
    if fleet is None:
        raise HTTPException(status_code=404, detail={"code": "fleet_not_found", "message": "Fleet not found."})
    return fleet


@app.post(
    "/api/v1/fleets",
    response_model=FleetResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["fleets"],
)
def fleet_create(payload: FleetWrite, user: CurrentUser) -> Fleet:
    if not user.is_mechanic:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "forbidden", "message": "Only mechanics can create fleets."},
        )
    form = FleetForm(payload.model_dump(exclude_unset=True))
    if not form.is_valid():
        raise _form_error(form)
    fleet = form.save(commit=False)
    fleet.created_by = user
    fleet.save()
    FleetMembership.objects.create(fleet=fleet, user=user, role=FleetMembership.ROLE_OWNER)
    return fleet


@app.patch(
    "/api/v1/fleets/{fleet_id}",
    response_model=FleetResponse,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["fleets"],
)
def fleet_update(fleet_id: UUID, payload: FleetWrite, user: CurrentUser) -> Fleet:
    fleet = fleets_for_user(user).filter(pk=fleet_id).first()
    if fleet is None:
        raise HTTPException(status_code=404, detail={"code": "fleet_not_found", "message": "Fleet not found."})
    if not FleetSharingPermissions(user, fleet).can_manage_members:
        raise PermissionDenied("The user cannot edit this fleet.")
    values = {"name": fleet.name, "description": fleet.description}
    values.update(payload.model_dump(exclude_unset=True))
    form = FleetForm(values, instance=fleet)
    if not form.is_valid():
        raise _form_error(form)
    return form.save()


@app.get(
    "/api/v1/cars/{car_id}",
    response_model=CarResponse,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["cars"],
)
def car_detail(car_id: UUID, user: CurrentUser) -> Car:
    car = cars_for_user(user).filter(pk=car_id).first()
    if car is None:
        raise HTTPException(status_code=404, detail={"code": "car_not_found", "message": "Car not found."})
    return car


@app.post(
    "/api/v1/fleets/{fleet_id}/cars",
    response_model=CarResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["cars"],
)
def car_create(fleet_id: UUID, payload: CarWrite, user: CurrentUser) -> Car:
    fleet = fleets_for_user(user).filter(pk=fleet_id).first()
    if fleet is None:
        raise HTTPException(status_code=404, detail={"code": "fleet_not_found", "message": "Fleet not found."})
    require_fleet_access(user, fleet, write=True)
    form = CarForm(payload.model_dump(exclude_unset=True), user=user, fleet=fleet)
    if not form.is_valid():
        raise _form_error(form)
    return create_car(user, fleet, **form.cleaned_data)


@app.patch(
    "/api/v1/cars/{car_id}",
    response_model=CarResponse,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["cars"],
)
def car_update(car_id: UUID, payload: CarWrite, user: CurrentUser) -> Car:
    car = cars_for_user(user).select_related("fleet").filter(pk=car_id).first()
    if car is None:
        raise HTTPException(status_code=404, detail={"code": "car_not_found", "message": "Car not found."})
    require_car_access(user, car, write=True)
    values = {
        field: getattr(car, field)
        for field in ("usual_name", "make", "model", "colour", "year", "vin", "license_plate", "mileage")
    }
    values.update(payload.model_dump(exclude_unset=True))
    form = CarForm(values, instance=car, user=user, fleet=car.fleet)
    if not form.is_valid():
        raise _form_error(form)
    return form.save()
