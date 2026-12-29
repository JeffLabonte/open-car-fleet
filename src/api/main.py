from __future__ import annotations

import logging
import os
from uuid import UUID

import django
from django.core.cache import caches
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.urls import reverse
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from redis.exceptions import RedisError
from starlette.exceptions import HTTPException as StarletteHTTPException

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "settings.settings")
django.setup()

from api.auth import CurrentUser  # noqa: E402
from api.rate_limit import enforce_rate_limit  # noqa: E402
from api.schemas import (  # noqa: E402
    AttachmentResponse,
    CarDocResponse,
    CarDocWrite,
    CarResponse,
    CarWrite,
    ErrorResponse,
    FleetMemberResponse,
    FleetResponse,
    FleetWrite,
    InspectionResponse,
    InspectionWrite,
    InvitationResponse,
    InvitationWrite,
    OnboardingWrite,
    ReportResponse,
    ReportWrite,
    RoleWrite,
    UserResponse,
    UserWrite,
    WorkJobResponse,
    WorkJobWrite,
)
from api.telemetry import router as telemetry_router  # noqa: E402
from car_docs.models import CarDoc  # noqa: E402
from shop.forms.base import validate_uploaded_file  # noqa: E402
from shop.forms.car import CarForm  # noqa: E402
from shop.forms.fleet import FleetForm  # noqa: E402
from shop.forms.inspection import DraftInspectionPointForm, InspectionPointForm, create_inspection_points  # noqa: E402
from shop.forms.job import WorkJobForm  # noqa: E402
from shop.forms.onboarding import OnboardingForm  # noqa: E402
from shop.forms.profile import ShopUserProfileForm  # noqa: E402
from shop.forms.report import ReportForm  # noqa: E402
from shop.models.attachment import Attachment  # noqa: E402
from shop.models.car import Car  # noqa: E402
from shop.models.fleet import Fleet, FleetMembership  # noqa: E402
from shop.models.inspection import Inspection  # noqa: E402
from shop.models.job import WorkJob  # noqa: E402
from shop.models.report import Report  # noqa: E402
from shop.permissions import FleetSharingPermissions  # noqa: E402
from shop.services.attachments import ATTACHMENT_USER_STAGED_QUOTA_BYTES, save_attachments  # noqa: E402
from shop.services.authorization import cars_for_user, fleets_for_user, require_car_access, require_fleet_access  # noqa: E402
from shop.services.domain import create_car, create_car_doc, create_inspection, create_report, create_work_job  # noqa: E402
from shop.services.invitations import invite_to_fleet  # noqa: E402
from shop.services.telemetry import TelemetryError  # noqa: E402
from shop.validators import validate_external_link  # noqa: E402

app = FastAPI(
    title="Open Car Fleet API",
    version="1.0.0",
    description="Versioned API boundary for the incremental Django-to-FastAPI migration.",
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 429: {"model": ErrorResponse}},
)
app.include_router(telemetry_router)


@app.middleware("http")
async def protect_telemetry_responses(request: Request, call_next):
    sensitive = (
        request.url.path.startswith("/api/v1/telemetry/")
        or request.url.path.startswith("/api/v1/me/device-tokens")
        or "/trips" in request.url.path
    )
    try:
        response = await call_next(request)
    except Exception:
        if not sensitive:
            raise
        logging.getLogger(__name__).error("Telemetry request failed unexpectedly.")
        response = JSONResponse(
            status_code=503,
            content={"error": {"code": "telemetry_unavailable", "message": "Telemetry is temporarily unavailable."}},
        )
    if sensitive:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.exception_handler(TelemetryError)
async def telemetry_error_handler(request: Request, exc: TelemetryError) -> JSONResponse:
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": exc.message}})


allowed_origins = [item.strip() for item in os.getenv("API_ALLOWED_ORIGINS", "").split(",") if item.strip()]
if allowed_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-CSRFToken"],
    )


@app.exception_handler(HTTPException)
@app.exception_handler(StarletteHTTPException)
async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "request_error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content={"error": detail}, headers=exc.headers)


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
    try:
        cache = caches["ratelimit"]
        cache.set("open-car-fleet:api-healthcheck", "ok", timeout=5)
        cache.delete("open-car-fleet:api-healthcheck")
    except (ConnectionError, RedisError, TimeoutError) as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"code": "cache_unavailable", "message": "Redis is not ready."},
        ) from exc
    return {"status": "ready"}


@app.get("/api/v1/me", response_model=UserResponse, dependencies=[Depends(enforce_rate_limit)], tags=["identity"])
def me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@app.patch("/api/v1/me", response_model=UserResponse, tags=["identity"])
def update_me(payload: UserWrite, user: CurrentUser) -> UserResponse:
    values = {
        field: getattr(user, field)
        for field in ("first_name", "last_name", "username", "email", "phone_number", "display_name", "is_mechanic")
    }
    values.update(payload.model_dump(exclude_unset=True))
    form = ShopUserProfileForm(values, instance=user)
    if not form.is_valid():
        raise _form_error(form)
    form.save()
    return UserResponse.model_validate(user)


@app.post("/api/v1/me/onboarding", response_model=UserResponse, tags=["identity"])
def complete_onboarding(payload: OnboardingWrite, user: CurrentUser) -> UserResponse:
    form = OnboardingForm(payload.model_dump())
    if not form.is_valid():
        raise _form_error(form)
    user.first_name = form.cleaned_data["first_name"]
    user.last_name = form.cleaned_data["last_name"]
    user.username = form.build_username()
    user.is_mechanic = form.cleaned_data["is_mechanic"]
    user.onboarding_completed = True
    user.save(update_fields=["first_name", "last_name", "username", "is_mechanic", "onboarding_completed"])
    return UserResponse.model_validate(user)


def _invitation_response(invitation: object, request: Request | None = None) -> InvitationResponse:
    accept_url = None
    if request is not None:
        accept_url = (
            f"{str(request.base_url).rstrip('/')}{reverse('shop-fleet-invitation-accept', args=[invitation.token])}"
        )
    return InvitationResponse(
        id=invitation.pk,
        fleet_id=invitation.fleet_id,
        invited_email=invitation.invited_email,
        role=invitation.role,
        status=invitation.status,
        message=invitation.message,
        expires_at=invitation.expires_at,
        accept_url=accept_url,
    )


@app.get("/api/v1/fleets/{fleet_id}/members", response_model=list[FleetMemberResponse], tags=["fleets"])
def fleet_members(fleet_id: UUID, user: CurrentUser) -> list[FleetMemberResponse]:
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id), code="fleet_not_found", message="Fleet not found."
    )
    return [
        FleetMemberResponse(
            id=membership.user_id,
            username=membership.user.username,
            display_name=membership.user.display_name or membership.user.username,
            email=membership.user.email,
            role=membership.role,
            is_mechanic=membership.user.is_mechanic,
        )
        for membership in fleet.memberships.select_related("user").order_by("user__username")
    ]


@app.get("/api/v1/fleets/{fleet_id}/invitations", response_model=list[InvitationResponse], tags=["fleets"])
def fleet_invitations(fleet_id: UUID, request: Request, user: CurrentUser) -> list[InvitationResponse]:
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id), code="fleet_not_found", message="Fleet not found."
    )
    if not FleetSharingPermissions(user, fleet).can_manage_members:
        raise PermissionDenied
    return [_invitation_response(item, request) for item in fleet.invitations.order_by("-created_at")]


@app.post("/api/v1/fleets/{fleet_id}/invitations", response_model=InvitationResponse, status_code=201, tags=["fleets"])
def create_invitation(
    fleet_id: UUID, payload: InvitationWrite, request: Request, user: CurrentUser
) -> InvitationResponse:
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id), code="fleet_not_found", message="Fleet not found."
    )
    permissions = FleetSharingPermissions(user, fleet)
    if payload.role not in permissions.can_invite_with_role:
        raise PermissionDenied
    if payload.role not in dict(FleetMembership.ROLE_CHOICES):
        raise HTTPException(status_code=422, detail={"code": "invalid_role", "message": "Invalid fleet role."})

    class _RequestAdapter:
        def build_absolute_uri(self, path: str) -> str:
            return f"{str(request.base_url).rstrip('/')}{path}"

    result = invite_to_fleet(
        _RequestAdapter(),
        fleet,
        invited_email=payload.invited_email.strip().lower(),
        role=payload.role,
        message=payload.message,
        invited_by=user,
        expires_in_days=payload.expires_in_days,
    )
    return _invitation_response(result.invitation, request)


@app.post("/api/v1/fleet-invitations/{token}/accept", response_model=InvitationResponse, tags=["fleets"])
def accept_invitation(token: UUID, request: Request, user: CurrentUser) -> InvitationResponse:
    from django.utils import timezone

    from shop.models.fleet import FleetInvitation

    invitation = _visible_or_not_found(
        FleetInvitation.objects.select_related("fleet").filter(token=token),
        code="invitation_not_found",
        message="Invitation not found.",
    )
    if invitation.status != FleetInvitation.STATUS_PENDING or invitation.is_expired:
        if invitation.status == FleetInvitation.STATUS_PENDING and invitation.is_expired:
            invitation.status = FleetInvitation.STATUS_EXPIRED
            invitation.save(update_fields=["status", "updated_at"])
        raise HTTPException(
            status_code=410, detail={"code": "invitation_expired", "message": "Invitation is no longer active."}
        )
    if invitation.invited_email.casefold() != user.email.casefold():
        raise PermissionDenied
    with transaction.atomic():
        FleetMembership.objects.update_or_create(fleet=invitation.fleet, user=user, defaults={"role": invitation.role})
        invitation.status = FleetInvitation.STATUS_ACCEPTED
        invitation.accepted_at = timezone.now()
        invitation.accepted_by = user
        invitation.save(update_fields=["status", "accepted_at", "accepted_by", "updated_at"])
    return _invitation_response(invitation, request)


@app.patch("/api/v1/fleets/{fleet_id}/members/{member_id}/role", response_model=FleetMemberResponse, tags=["fleets"])
def update_member_role(fleet_id: UUID, member_id: int, payload: RoleWrite, user: CurrentUser) -> FleetMemberResponse:
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id), code="fleet_not_found", message="Fleet not found."
    )
    permissions = FleetSharingPermissions(user, fleet)
    membership = _visible_or_not_found(
        fleet.memberships.select_related("user").filter(user_id=member_id),
        code="member_not_found",
        message="Member not found.",
    )
    if payload.role not in permissions.can_change_role_to or not permissions.can_manage_member(membership.role):
        raise PermissionDenied
    membership.role = payload.role
    membership.save(update_fields=["role", "updated_at"])
    return FleetMemberResponse(
        id=membership.user_id,
        username=membership.user.username,
        display_name=membership.user.display_name or membership.user.username,
        email=membership.user.email,
        role=membership.role,
        is_mechanic=membership.user.is_mechanic,
    )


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
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id),
        code="fleet_not_found",
        message="Fleet not found.",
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


def _visible_or_not_found(queryset: object, *, code: str, message: str) -> object:
    instance = queryset.first()
    if instance is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": code, "message": message})
    return instance


def _attachment_response(attachment: Attachment) -> AttachmentResponse:
    return AttachmentResponse(
        id=attachment.pk,
        name=attachment.display_name,
        kind=attachment.kind,
        source_type=attachment.source_type,
        mime_type=attachment.mime_type,
        url=attachment.url or None,
        file_url=f"/attachments/{attachment.pk}/file/" if attachment.file and attachment.content_type_id else None,
    )


def _attachments(parent: object) -> list[AttachmentResponse]:
    return [_attachment_response(item) for item in parent.attachments.all()]


def _staged(user: object, ids: list[int]) -> list[Attachment]:
    unique_ids = list(dict.fromkeys(ids))
    if not unique_ids:
        return []
    rows = list(
        Attachment.objects.filter(
            pk__in=unique_ids, uploaded_by=user, content_type__isnull=True, source_type=Attachment.SOURCE_UPLOAD
        )
    )
    if len(rows) != len(unique_ids):
        raise HTTPException(
            status_code=422,
            detail={"code": "invalid_attachments", "message": "Some uploaded files are no longer available."},
        )
    return rows


def _form_values(payload: object, existing: object | None = None) -> dict:
    values = {}
    if existing is not None:
        for field in payload.model_fields:
            if hasattr(existing, field):
                values[field] = getattr(existing, field)
        if "required_items" in values:
            values["required_items"] = "\n".join(values["required_items"] or [])
    values.update(payload.model_dump(exclude_unset=True))
    if "required_items" in values and isinstance(values["required_items"], list):
        values["required_items"] = "\n".join(values["required_items"])
    return values


def _validated_external_links(links: list[str]) -> list[str]:
    try:
        return [validate_external_link(link) for link in links]
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={"code": "validation_error", "message": str(exc)},
        ) from exc


@app.get(
    "/api/v1/fleets/{fleet_id}",
    response_model=FleetResponse,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["fleets"],
)
def fleet_detail(fleet_id: UUID, user: CurrentUser) -> Fleet:
    return _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id),
        code="fleet_not_found",
        message="Fleet not found.",
    )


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
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id),
        code="fleet_not_found",
        message="Fleet not found.",
    )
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
    return _visible_or_not_found(
        cars_for_user(user).filter(pk=car_id),
        code="car_not_found",
        message="Car not found.",
    )


@app.post(
    "/api/v1/fleets/{fleet_id}/cars",
    response_model=CarResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(enforce_rate_limit)],
    tags=["cars"],
)
def car_create(fleet_id: UUID, payload: CarWrite, user: CurrentUser) -> Car:
    fleet = _visible_or_not_found(
        fleets_for_user(user).filter(pk=fleet_id),
        code="fleet_not_found",
        message="Fleet not found.",
    )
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
    car = _visible_or_not_found(
        cars_for_user(user).select_related("fleet").filter(pk=car_id),
        code="car_not_found",
        message="Car not found.",
    )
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


@app.get("/api/v1/cars/{car_id}/work-jobs", response_model=list[WorkJobResponse], tags=["maintenance"])
def car_work_jobs(car_id: UUID, user: CurrentUser) -> list[WorkJob]:
    car = _visible_or_not_found(cars_for_user(user).filter(pk=car_id), code="car_not_found", message="Car not found.")
    return list(WorkJob.objects.filter(car=car).order_by("-planned_date", "-created_at"))


@app.post("/api/v1/cars/{car_id}/work-jobs", response_model=WorkJobResponse, status_code=201, tags=["maintenance"])
def work_job_create(car_id: UUID, payload: WorkJobWrite, user: CurrentUser) -> WorkJob:
    car = _visible_or_not_found(
        cars_for_user(user).select_related("fleet").filter(pk=car_id), code="car_not_found", message="Car not found."
    )
    require_car_access(user, car, write=True)
    values = _form_values(payload)
    values.setdefault("status", WorkJob.STATUS_PENDING)
    values.setdefault("urgency", "ahead")
    form = WorkJobForm(values, user=user, fleet=car.fleet, car=car)
    if not form.is_valid():
        raise _form_error(form)
    return create_work_job(user, car, **form.cleaned_data)


@app.patch("/api/v1/work-jobs/{job_id}", response_model=WorkJobResponse, tags=["maintenance"])
def work_job_update(job_id: int, payload: WorkJobWrite, user: CurrentUser) -> WorkJob:
    job = _visible_or_not_found(
        WorkJob.objects.select_related("car", "car__fleet").filter(car__in=cars_for_user(user), pk=job_id),
        code="work_job_not_found",
        message="Work job not found.",
    )
    require_car_access(user, job.car, write=True)
    form = WorkJobForm(_form_values(payload, job), instance=job, user=user, fleet=job.car.fleet, car=job.car)
    if not form.is_valid():
        raise _form_error(form)
    return form.save()


def _report_response(report: Report) -> ReportResponse:
    return ReportResponse(
        **{field: getattr(report, field) for field in ReportResponse.model_fields if field != "attachments"},
        attachments=_attachments(report),
    )


@app.get("/api/v1/cars/{car_id}/reports", response_model=list[ReportResponse], tags=["maintenance"])
def car_reports(car_id: UUID, user: CurrentUser) -> list[ReportResponse]:
    car = _visible_or_not_found(cars_for_user(user).filter(pk=car_id), code="car_not_found", message="Car not found.")
    return [
        _report_response(report)
        for report in Report.objects.filter(car=car)
        .prefetch_related("attachments")
        .order_by("-date_done", "-created_at")
    ]


@app.post("/api/v1/cars/{car_id}/reports", response_model=ReportResponse, status_code=201, tags=["maintenance"])
def report_create(car_id: UUID, payload: ReportWrite, user: CurrentUser) -> ReportResponse:
    car = _visible_or_not_found(
        cars_for_user(user).select_related("fleet").filter(pk=car_id), code="car_not_found", message="Car not found."
    )
    require_car_access(user, car, write=True)
    values = _form_values(payload)
    values.pop("external_links", None)
    values.pop("staged_attachment_ids", None)
    form = ReportForm(values, user=user, fleet=car.fleet, car=car)
    if not form.is_valid():
        raise _form_error(form)
    staged = _staged(user, payload.staged_attachment_ids)
    with transaction.atomic():
        report_values = {
            field: value
            for field, value in form.cleaned_data.items()
            if field not in {"external_links", "attachments", "staged_attachments"}
        }
        report = create_report(user, car, **report_values)
        save_attachments(report, [], _validated_external_links(payload.external_links), staged=staged)
    return _report_response(report)


@app.patch("/api/v1/reports/{report_id}", response_model=ReportResponse, tags=["maintenance"])
def report_update(report_id: int, payload: ReportWrite, user: CurrentUser) -> ReportResponse:
    report = _visible_or_not_found(
        Report.objects.select_related("car", "car__fleet").filter(car__in=cars_for_user(user), pk=report_id),
        code="report_not_found",
        message="Report not found.",
    )
    require_car_access(user, report.car, write=True)
    values = _form_values(payload, report)
    values.pop("external_links", None)
    values.pop("staged_attachment_ids", None)
    form = ReportForm(values, instance=report, user=user, fleet=report.car.fleet, car=report.car)
    if not form.is_valid():
        raise _form_error(form)
    staged = _staged(user, payload.staged_attachment_ids)
    with transaction.atomic():
        report = form.save()
        save_attachments(report, [], _validated_external_links(payload.external_links), staged=staged)
    return _report_response(report)


def _inspection_response(inspection: Inspection) -> InspectionResponse:
    return InspectionResponse(
        id=inspection.pk,
        car_id=inspection.car_id,
        inspected_at=inspection.inspected_at,
        mileage=inspection.mileage,
        notes=inspection.notes,
        enabled_categories=inspection.enabled_categories or [],
        is_draft=inspection.is_draft,
        created_by_id=inspection.created_by_id,
        points=[
            {
                "id": point.pk,
                "category": point.category,
                "category_label": point.category_label,
                "group": point.group,
                "code": point.code,
                "label": point.label,
                "status": point.status,
                "measurement": point.measurement,
                "notes": point.notes,
            }
            for point in inspection.points.all()
        ],
        attachments=_attachments(inspection),
    )


def _save_inspection_payload(
    inspection: Inspection, payload: InspectionWrite, *, finalize: bool, user: object
) -> Inspection:
    form_values = payload.model_dump(exclude={"points", "external_links", "staged_attachment_ids"}, exclude_unset=True)
    form_values.setdefault("inspected_at", inspection.inspected_at)
    form_values.setdefault("mileage", inspection.mileage)
    form_values.setdefault("notes", inspection.notes)
    form_values.setdefault("enabled_categories", inspection.enabled_categories or [])
    form = __import__("shop.forms.inspection", fromlist=["InspectionForm"]).InspectionForm(
        form_values, instance=inspection, user=user
    )
    if not form.is_valid():
        raise _form_error(form)
    point_payloads = {item.get("id"): item for item in payload.points}
    points = (
        inspection.points.all()
        if finalize
        else [point for point in inspection.points.all() if point.pk in point_payloads]
    )
    for point in points:
        item = point_payloads.get(point.pk, {})
        point_form = (InspectionPointForm if finalize else DraftInspectionPointForm)(
            {
                "status": item.get("status", point.status),
                "measurement": item.get("measurement", point.measurement),
                "notes": item.get("notes", point.notes),
            },
            instance=point,
        )
        if not point_form.is_valid():
            raise _form_error(point_form)
        point_form.save()
    with transaction.atomic():
        form.save()
        if finalize:
            inspection.is_draft = False
            inspection.save(update_fields=["is_draft", "updated_at"])
        save_attachments(
            inspection,
            [],
            _validated_external_links(form.cleaned_data.get("external_links", [])),
            staged=_staged(user, payload.staged_attachment_ids),
        )
    return inspection


@app.get("/api/v1/cars/{car_id}/inspections", response_model=list[InspectionResponse], tags=["inspections"])
def car_inspections(car_id: UUID, user: CurrentUser) -> list[InspectionResponse]:
    car = _visible_or_not_found(cars_for_user(user).filter(pk=car_id), code="car_not_found", message="Car not found.")
    rows = (
        Inspection.objects.filter(car=car)
        .prefetch_related("points", "attachments")
        .order_by(*Inspection.LATEST_ORDERING)
    )
    return [_inspection_response(row) for row in rows]


@app.post("/api/v1/cars/{car_id}/inspections", response_model=InspectionResponse, status_code=201, tags=["inspections"])
def inspection_create(car_id: UUID, payload: InspectionWrite, user: CurrentUser) -> InspectionResponse:
    car = _visible_or_not_found(
        cars_for_user(user).select_related("fleet").filter(pk=car_id), code="car_not_found", message="Car not found."
    )
    require_car_access(user, car, write=True)
    with transaction.atomic():
        inspection = create_inspection(
            user,
            car,
            inspected_at=payload.inspected_at,
            mileage=payload.mileage,
            notes=payload.notes,
            enabled_categories=payload.enabled_categories,
            is_draft=True,
        )
        create_inspection_points(inspection)
        if payload.enabled_categories:
            inspection.save(update_fields=["enabled_categories"])
    return _inspection_response(_save_inspection_payload(inspection, payload, finalize=False, user=user))


@app.patch("/api/v1/inspections/{inspection_id}", response_model=InspectionResponse, tags=["inspections"])
def inspection_update(inspection_id: int, payload: InspectionWrite, user: CurrentUser) -> InspectionResponse:
    inspection = _visible_or_not_found(
        Inspection.objects.select_related("car", "car__fleet")
        .prefetch_related("points", "attachments")
        .filter(car__in=cars_for_user(user), pk=inspection_id),
        code="inspection_not_found",
        message="Inspection not found.",
    )
    require_car_access(user, inspection.car, write=True)
    if not inspection.is_draft:
        raise HTTPException(
            status_code=409,
            detail={"code": "inspection_finalized", "message": "Finalized inspections cannot be edited."},
        )
    return _inspection_response(_save_inspection_payload(inspection, payload, finalize=False, user=user))


@app.post("/api/v1/inspections/{inspection_id}/finalize", response_model=InspectionResponse, tags=["inspections"])
def inspection_finalize(inspection_id: int, payload: InspectionWrite, user: CurrentUser) -> InspectionResponse:
    inspection = _visible_or_not_found(
        Inspection.objects.select_related("car", "car__fleet")
        .prefetch_related("points", "attachments")
        .filter(car__in=cars_for_user(user), pk=inspection_id),
        code="inspection_not_found",
        message="Inspection not found.",
    )
    require_car_access(user, inspection.car, write=True)
    if not inspection.is_draft:
        return _inspection_response(inspection)
    return _inspection_response(_save_inspection_payload(inspection, payload, finalize=True, user=user))


@app.delete("/api/v1/inspections/{inspection_id}", status_code=204, tags=["inspections"])
def inspection_delete(inspection_id: int, user: CurrentUser) -> None:
    inspection = _visible_or_not_found(
        Inspection.objects.filter(car__in=cars_for_user(user), pk=inspection_id),
        code="inspection_not_found",
        message="Inspection not found.",
    )
    require_car_access(user, inspection.car, write=True)
    if not inspection.is_draft:
        raise HTTPException(
            status_code=409,
            detail={"code": "inspection_finalized", "message": "Finalized inspections cannot be deleted."},
        )
    inspection.delete()


def _doc_response(doc: CarDoc) -> CarDocResponse:
    return CarDocResponse(
        id=doc.pk, car_id=doc.car_id, title=doc.title, content=doc.content, attachments=_attachments(doc)
    )


@app.get("/api/v1/cars/{car_id}/documents", response_model=list[CarDocResponse], tags=["documents"])
def car_documents(car_id: UUID, user: CurrentUser) -> list[CarDocResponse]:
    car = _visible_or_not_found(cars_for_user(user).filter(pk=car_id), code="car_not_found", message="Car not found.")
    return [_doc_response(doc) for doc in CarDoc.objects.filter(car=car).prefetch_related("attachments")]


@app.post("/api/v1/cars/{car_id}/documents", response_model=CarDocResponse, status_code=201, tags=["documents"])
def document_create(car_id: UUID, payload: CarDocWrite, user: CurrentUser) -> CarDocResponse:
    car = _visible_or_not_found(cars_for_user(user).filter(pk=car_id), code="car_not_found", message="Car not found.")
    require_car_access(user, car, write=True)
    doc = create_car_doc(user, car, title=payload.title, content=payload.content)
    save_attachments(doc, [], [], staged=_staged(user, payload.staged_attachment_ids))
    return _doc_response(doc)


@app.patch("/api/v1/documents/{document_id}", response_model=CarDocResponse, tags=["documents"])
def document_update(document_id: int, payload: CarDocWrite, user: CurrentUser) -> CarDocResponse:
    doc = _visible_or_not_found(
        CarDoc.objects.select_related("car", "car__fleet").filter(car__in=cars_for_user(user), pk=document_id),
        code="document_not_found",
        message="Document not found.",
    )
    require_car_access(user, doc.car, write=True)
    doc.title, doc.content = payload.title, payload.content
    doc.save(update_fields=["title", "content", "updated_at"])
    save_attachments(doc, [], [], staged=_staged(user, payload.staged_attachment_ids))
    return _doc_response(doc)


@app.delete("/api/v1/documents/{document_id}", status_code=204, tags=["documents"])
def document_delete(document_id: int, user: CurrentUser) -> None:
    doc = _visible_or_not_found(
        CarDoc.objects.filter(car__in=cars_for_user(user), pk=document_id),
        code="document_not_found",
        message="Document not found.",
    )
    require_car_access(user, doc.car, write=True)
    doc.delete()


@app.post("/api/v1/attachments/staged", response_model=AttachmentResponse, status_code=201, tags=["attachments"])
def attachment_stage(user: CurrentUser, file: UploadFile = File(...)) -> AttachmentResponse:
    import io

    from django.contrib.auth import get_user_model
    from django.core.files.uploadedfile import InMemoryUploadedFile
    from django.db import transaction as db_transaction

    data = file.file.read()
    upload = InMemoryUploadedFile(
        io.BytesIO(data), "file", file.filename or "attachment", file.content_type or "", len(data), None
    )
    try:
        validate_uploaded_file(upload)
    except Exception as exc:
        raise HTTPException(status_code=422, detail={"code": "invalid_attachment", "message": str(exc)}) from exc
    with db_transaction.atomic():
        get_user_model().objects.select_for_update().get(pk=user.pk)
        current = sum(
            (
                row.file.size
                for row in Attachment.objects.filter(uploaded_by=user, content_type__isnull=True)
                if row.file
            ),
            0,
        )
        if current + len(data) > ATTACHMENT_USER_STAGED_QUOTA_BYTES:
            raise HTTPException(
                status_code=413, detail={"code": "attachment_quota_exceeded", "message": "Upload quota exceeded."}
            )
        attachment = Attachment(
            uploaded_by=user, file=upload, display_name=file.filename or "attachment", mime_type=file.content_type or ""
        )
        attachment.save()
    return _attachment_response(attachment)
