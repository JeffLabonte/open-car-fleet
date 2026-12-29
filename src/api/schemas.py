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
