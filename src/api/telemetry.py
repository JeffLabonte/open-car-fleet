import logging
from typing import Annotated
from uuid import UUID

from django.core.cache import caches
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response

from api.auth import CurrentUser
from api.telemetry_schemas import (
    VIN,
    DeviceCreated,
    DeviceResponse,
    DeviceWrite,
    PointsResponse,
    PointsWrite,
    TripResponse,
    TripWrite,
    VehicleResponse,
)
from shop.models.telemetry import DeviceToken, TelemetryPoint, TelemetryTrip
from shop.services.authorization import cars_for_user
from shop.services.telemetry import (
    append_points,
    create_device_token,
    revoke_device_token,
    token_digest,
    upsert_trip,
    vehicle_for_device,
)

router = APIRouter(tags=["telemetry"])


def quota(key: str, limit: int) -> None:
    try:
        cache = caches["ratelimit"]
        count = 1 if cache.add(key, 1, 60) else cache.incr(key)
    except Exception as exc:
        logging.getLogger(__name__).error("Telemetry rate-limit cache is unavailable.")
        raise HTTPException(
            503, {"code": "rate_limit_unavailable", "message": "Request protection is temporarily unavailable."}
        ) from exc
    if count > limit:
        raise HTTPException(
            429, {"code": "rate_limited", "message": "Too many requests; retry later."}, headers={"Retry-After": "60"}
        )


def current_device(request: Request) -> DeviceToken:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    device = None
    if scheme.lower() == "bearer" and token.startswith("ocfd_") and len(token) <= 200:
        device = (
            DeviceToken.objects.select_related("user")
            .filter(digest=token_digest(token), revoked_at__isnull=True, user__is_active=True)
            .first()
        )
    if device is None:
        host = request.client.host if request.client else "unknown"
        quota(f"telemetry:unauthenticated:{host}", 120)
        raise HTTPException(
            401,
            {"code": "invalid_authentication", "message": "A valid device token is required."},
            headers={"WWW-Authenticate": "Bearer"},
        )
    quota(f"telemetry:device:{device.pk}", 120)
    return device


CurrentDevice = Annotated[DeviceToken, Depends(current_device)]


@router.get("/api/v1/telemetry/vehicles/{vin}", response_model=VehicleResponse)
def lookup_vehicle(vin: VIN, device: CurrentDevice):
    car = vehicle_for_device(device.user, vin)
    return VehicleResponse(car_id=car.pk, vin=car.vin, usual_name=car.usual_name)


@router.put("/api/v1/telemetry/trips/{client_trip_id}", response_model=TripResponse)
def put_trip(client_trip_id: UUID, payload: TripWrite, device: CurrentDevice):
    trip = upsert_trip(device.user, client_trip_id, payload.model_dump(exclude_unset=True, exclude_none=True))
    return TripResponse(trip_id=trip.pk, car_id=trip.car_id)


@router.post("/api/v1/telemetry/trips/{client_trip_id}/points", response_model=PointsResponse)
def post_points(client_trip_id: UUID, payload: PointsWrite, device: CurrentDevice):
    accepted, duplicates = append_points(
        device.user, client_trip_id, [point.model_dump(exclude_none=True) for point in payload.points]
    )
    return PointsResponse(accepted=accepted, duplicates=duplicates)


@router.get("/api/v1/me/device-tokens", response_model=list[DeviceResponse])
def list_devices(user: CurrentUser):
    return DeviceToken.objects.filter(user=user).order_by("-created_at")


@router.post("/api/v1/me/device-tokens", response_model=DeviceCreated)
def create_device(payload: DeviceWrite, user: CurrentUser):
    device, token = create_device_token(user, payload.label)
    return DeviceCreated(**DeviceResponse.model_validate(device).model_dump(), token=token)


@router.delete("/api/v1/me/device-tokens/{token_id}", status_code=204)
def revoke_device(token_id: int, user: CurrentUser):
    revoke_device_token(user, token_id)
    return Response(status_code=204)


@router.get("/api/v1/cars/{car_id}/trips")
def car_trips(car_id: UUID, user: CurrentUser, offset: Annotated[int, Query(ge=0)] = 0):
    car = cars_for_user(user).filter(pk=car_id).first()
    if car is None:
        raise HTTPException(404, {"code": "car_not_found", "message": "Car not found."})
    trips = list(car.telemetry_trips.all()[offset : offset + 51])
    return {
        "items": [
            {
                "trip_id": trip.pk,
                "client_trip_id": trip.client_trip_id,
                "vin": trip.vin,
                "started_at": trip.started_at,
                "ended_at": trip.ended_at,
                "obd_distance_km": trip.obd_distance_km,
                "gps_distance_km": trip.gps_distance_km,
                "fuel_consumed_l": trip.fuel_consumed_l,
            }
            for trip in trips[:50]
        ],
        "next_offset": offset + 50 if len(trips) > 50 else None,
        "recorded_mileage_km": car.mileage,
    }


@router.get("/api/v1/cars/{car_id}/trips/{trip_id}/points")
def trip_points(
    car_id: UUID,
    trip_id: UUID,
    user: CurrentUser,
    after_seq: Annotated[int, Query(ge=-1)] = -1,
):
    trip = TelemetryTrip.objects.filter(pk=trip_id, car_id=car_id, car__fleet__members=user).first()
    if trip is None:
        raise HTTPException(404, {"code": "trip_not_found", "message": "Trip not found."})
    fields = [field.name for field in TelemetryPoint._meta.fields if field.name not in {"id", "trip"}]
    points = list(trip.points.filter(seq__gt=after_seq).values(*fields)[:501])
    return {"items": points[:500], "next_after_seq": points[499]["seq"] if len(points) > 500 else None}
