from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class APIError(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: APIError


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    email: str
    display_name: str


class FleetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str


class CarResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    fleet_id: UUID
    usual_name: str
    make: str
    model: str
    colour: str
    year: int | None
    vin: str | None
    license_plate: str
    mileage: int | None


class FleetWrite(BaseModel):
    name: str | None = None
    description: str | None = None


class CarWrite(BaseModel):
    usual_name: str | None = None
    make: str | None = None
    model: str | None = None
    colour: str | None = None
    year: int | None = None
    vin: str | None = None
    license_plate: str | None = None
    mileage: int | None = None
