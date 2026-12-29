from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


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
    first_name: str
    last_name: str
    phone_number: str
    is_mechanic: bool
    onboarding_completed: bool


class UserWrite(BaseModel):
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    email: str | None = None
    phone_number: str | None = None
    display_name: str | None = None
    is_mechanic: bool | None = None


class OnboardingWrite(BaseModel):
    first_name: str = ""
    last_name: str = ""
    is_mechanic: bool = False


class FleetMemberResponse(BaseModel):
    id: int
    username: str
    display_name: str
    email: str
    role: str
    is_mechanic: bool


class InvitationResponse(BaseModel):
    id: UUID
    fleet_id: UUID
    invited_email: str
    role: str
    status: str
    message: str
    expires_at: datetime | None
    accept_url: str | None = None


class InvitationWrite(BaseModel):
    invited_email: str
    role: str = "viewer"
    message: str = ""
    expires_in_days: int = Field(default=7, ge=1, le=30)


class RoleWrite(BaseModel):
    role: str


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


class AssignmentWrite(BaseModel):
    assigned_to: int | None = None
    assigned_shop: int | None = None


class AttachmentResponse(BaseModel):
    id: int
    name: str
    kind: str
    source_type: str
    mime_type: str
    url: str | None = None
    file_url: str | None = None


class WorkJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    car_id: UUID
    inspection_id: int | None
    title: str
    maintenance_type: str
    assigned_to_id: int | None
    assigned_shop_id: int | None
    planned_date: date | None
    done_date: date | None
    status: str
    urgency: str
    required_items: list[str]
    notes: str


class WorkJobWrite(AssignmentWrite):
    title: str
    maintenance_type: str = ""
    inspection_id: int | None = None
    planned_date: date | None = None
    done_date: date | None = None
    status: str = "pending"
    urgency: str = "ahead"
    required_items: list[str] = Field(default_factory=list)
    notes: str = ""


class ReportResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    car_id: UUID
    mileage: int | None
    job_name: str
    assigned_to_id: int | None
    assigned_shop_id: int | None
    date_done: date
    note: str
    additional_information: str
    attachments: list[AttachmentResponse] = []


class ReportWrite(AssignmentWrite):
    mileage: int | None = None
    job_name: str
    date_done: date
    note: str = ""
    additional_information: str = ""
    external_links: list[str] = Field(default_factory=list)
    staged_attachment_ids: list[int] = Field(default_factory=list)


class InspectionPointResponse(BaseModel):
    id: int
    category: str
    category_label: str
    group: str
    code: str
    label: str
    status: str
    measurement: str
    notes: str


class InspectionResponse(BaseModel):
    id: int
    car_id: UUID
    inspected_at: datetime
    mileage: int | None
    notes: str
    enabled_categories: list[str]
    is_draft: bool
    created_by_id: int | None
    points: list[InspectionPointResponse] = Field(default_factory=list)
    attachments: list[AttachmentResponse] = Field(default_factory=list)


class InspectionWrite(BaseModel):
    inspected_at: datetime | None = None
    mileage: int | None = None
    notes: str = ""
    enabled_categories: list[str] = Field(default_factory=list)
    points: list[dict[str, str | int]] = Field(default_factory=list)
    external_links: list[str] = Field(default_factory=list)
    staged_attachment_ids: list[int] = Field(default_factory=list)


class CarDocResponse(BaseModel):
    id: int
    car_id: UUID
    title: str
    content: str
    attachments: list[AttachmentResponse] = Field(default_factory=list)


class CarDocWrite(BaseModel):
    title: str
    content: str = ""
    staged_attachment_ids: list[int] = Field(default_factory=list)
