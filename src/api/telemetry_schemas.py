from datetime import datetime, timezone
from typing import Annotated
from uuid import UUID

from django.core.exceptions import ValidationError
from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, Field, model_validator

from shop.validators import validate_vin


def normalized_vin(value: str) -> str:
    try:
        vin = validate_vin(value)
    except ValidationError as exc:
        raise ValueError("Invalid VIN.") from exc
    if vin is None:
        raise ValueError("A VIN is required.")
    return vin


def iso_timestamp(value):
    if not isinstance(value, str) or "T" not in value:
        raise ValueError("An ISO-8601 timestamp with a timezone is required.")
    return value


VIN = Annotated[str, Field(strict=True), AfterValidator(normalized_vin)]
Timestamp = Annotated[
    AwareDatetime, BeforeValidator(iso_timestamp), AfterValidator(lambda value: value.astimezone(timezone.utc))
]
NonNegative = Annotated[float, Field(ge=0, strict=True)]


class TelemetryPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class TripWrite(TelemetryPayload):
    vin: VIN
    started_at: Timestamp
    ended_at: Timestamp | None = None
    obd_distance_km: NonNegative | None = None
    gps_distance_km: NonNegative | None = None
    fuel_consumed_l: NonNegative | None = None

    @model_validator(mode="after")
    def valid_time_order(self):
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("ended_at must not precede started_at.")
        return self


class PointWrite(TelemetryPayload):
    seq: Annotated[int, Field(ge=0, le=9223372036854775807, strict=True)]
    recorded_at: Timestamp
    latitude: Annotated[float, Field(ge=-90, le=90, strict=True)]
    longitude: Annotated[float, Field(ge=-180, le=180, strict=True)]
    accuracy_m: NonNegative | None = None
    altitude_m: Annotated[float, Field(strict=True)] | None = None
    bearing_deg: Annotated[float, Field(ge=0, lt=360, strict=True)] | None = None
    gps_speed_kmh: NonNegative | None = None
    obd_speed_kmh: NonNegative | None = None
    rpm: NonNegative | None = None
    fuel_level_pct: Annotated[float, Field(ge=0, le=100, strict=True)] | None = None
    coolant_temp_c: Annotated[float, Field(strict=True)] | None = None
    fuel_rate_lph: NonNegative | None = None


class PointsWrite(TelemetryPayload):
    points: Annotated[list[PointWrite], Field(max_length=500)]


class VehicleResponse(BaseModel):
    car_id: UUID
    vin: str
    usual_name: str


class TripResponse(BaseModel):
    trip_id: UUID
    car_id: UUID


class PointsResponse(BaseModel):
    accepted: int
    duplicates: int


class DeviceWrite(TelemetryPayload):
    label: Annotated[str, Field(min_length=1, max_length=100, strict=True)]

    @model_validator(mode="after")
    def nonblank_label(self):
        self.label = self.label.strip()
        if not self.label:
            raise ValueError("A device label is required.")
        return self


class DeviceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    label: str
    created_at: datetime
    revoked_at: datetime | None


class DeviceCreated(DeviceResponse):
    token: str
