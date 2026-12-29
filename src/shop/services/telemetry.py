import hashlib
import secrets
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from shop.models.telemetry import DeviceToken, TelemetryPoint, TelemetryTrip
from shop.models.user import ShopUser
from shop.services.authorization import cars_for_user, require_car_access


class TelemetryError(Exception):
    def __init__(self, status: int, code: str, message: str):
        self.status = status
        self.code = code
        self.message = message
        super().__init__(message)


def token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_device_token(user: ShopUser, label: str) -> tuple[DeviceToken, str]:
    token = f"ocfd_{secrets.token_urlsafe(32)}"
    device = DeviceToken.objects.create(user=user, label=label, digest=token_digest(token))
    return device, token


def revoke_device_token(user: ShopUser, token_id: int) -> None:
    if not DeviceToken.objects.filter(pk=token_id, user=user).update(revoked_at=timezone.now()):
        raise TelemetryError(404, "device_not_found", "Device token not found.")


def vehicle_for_device(user: ShopUser, vin: str):
    car = cars_for_user(user).select_related("fleet").filter(vin=vin).first()
    if car is None:
        raise TelemetryError(404, "vin_not_found", "Vehicle not found.")
    require_car_access(user, car, write=True)
    return car


def visible_trip(user: ShopUser, client_trip_id: UUID, *, lock: bool = False) -> TelemetryTrip:
    query = TelemetryTrip.objects
    if lock:
        query = query.select_for_update()
    trip = query.filter(client_trip_id=client_trip_id, car__fleet__members=user).first()
    if trip is None:
        raise TelemetryError(404, "trip_not_found", "Trip not found.")
    require_car_access(user, trip.car, write=True)
    return trip


@transaction.atomic
def upsert_trip(user: ShopUser, client_trip_id: UUID, values: dict) -> TelemetryTrip:
    vin = values.pop("vin")
    # get_or_create uses a savepoint and retries the unique client ID race.
    existing = TelemetryTrip.objects.filter(client_trip_id=client_trip_id).first()
    if existing is not None:
        if not cars_for_user(user).filter(pk=existing.car_id).exists():
            raise TelemetryError(404, "vin_not_found", "Vehicle not found.")
        require_car_access(user, existing.car, write=True)
        if existing.vin != vin:
            raise TelemetryError(409, "vin_mismatch", "The trip is already bound to a different VIN.")
        car = existing.car
    else:
        car = vehicle_for_device(user, vin)
    trip, _ = TelemetryTrip.objects.get_or_create(
        client_trip_id=client_trip_id, defaults={"car": car, "vin": vin, **values}
    )
    trip = TelemetryTrip.objects.select_for_update().get(pk=trip.pk)
    if trip.car_id != car.pk or trip.vin != vin:
        if not cars_for_user(user).filter(pk=trip.car_id).exists():
            raise TelemetryError(404, "vin_not_found", "Vehicle not found.")
        require_car_access(user, trip.car, write=True)
        raise TelemetryError(409, "vin_mismatch", "The trip is already bound to a different VIN.")
    require_car_access(user, trip.car, write=True)
    started_at = values.get("started_at", trip.started_at)
    ended_at = values.get("ended_at", trip.ended_at)
    if ended_at is not None and ended_at < started_at:
        raise TelemetryError(409, "trip_state_conflict", "Trip timestamps conflict; retry with a complete trip update.")
    for field, value in values.items():
        setattr(trip, field, value)
    trip.save(update_fields=[*values, "updated_at"])
    return trip


@transaction.atomic
def append_points(user: ShopUser, client_trip_id: UUID, points: list[dict]) -> tuple[int, int]:
    trip = visible_trip(user, client_trip_id, lock=True)
    unique = {}
    for point in points:
        unique.setdefault(point["seq"], point)
    existing = set(trip.points.filter(seq__in=unique).values_list("seq", flat=True))
    new = [TelemetryPoint(trip=trip, **point) for seq, point in unique.items() if seq not in existing]
    # The trip lock serializes all ingestion writers, preserving exact counts.
    TelemetryPoint.objects.bulk_create(new)
    return len(new), len(points) - len(new)
