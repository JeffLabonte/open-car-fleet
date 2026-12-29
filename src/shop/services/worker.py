from __future__ import annotations

import logging
import socket
import time
from datetime import timedelta
from typing import Any, Callable

from django.core.mail import EmailMessage
from django.db import transaction
from django.utils import timezone

from shop.models.worker_job import WorkerJob
from shop.services.attachments import purge_stale_staged_attachments
from shop.services.invitations import expire_stale_pending_invitations

logger = logging.getLogger(__name__)
STALE_CLAIM_AFTER = timedelta(minutes=10)
MAX_ERROR_LENGTH = 10_000


def enqueue_job(
    kind: str,
    payload: dict[str, Any] | None = None,
    *,
    idempotency_key: str | None = None,
    available_at: Any | None = None,
    max_attempts: int = 5,
) -> WorkerJob:
    """Create a durable job, returning the existing item for duplicate keys."""
    if idempotency_key:
        job, _ = WorkerJob.objects.get_or_create(
            idempotency_key=idempotency_key,
            defaults={
                "kind": kind,
                "payload": payload or {},
                "available_at": available_at or timezone.now(),
                "max_attempts": max_attempts,
            },
        )
        return job
    return WorkerJob.objects.create(
        kind=kind,
        payload=payload or {},
        available_at=available_at or timezone.now(),
        max_attempts=max_attempts,
    )


def enqueue_periodic_jobs() -> None:
    """Schedule the small built-in maintenance tasks once per hour."""
    hour = timezone.now().strftime("%Y%m%d%H")
    enqueue_job("cleanup_staged_attachments", idempotency_key=f"cleanup:{hour}")
    enqueue_job("expire_invitations", idempotency_key=f"expire-invitations:{hour}")


def claim_job(worker_id: str) -> WorkerJob | None:
    """Atomically claim one ready job, reclaiming abandoned claims."""
    now = timezone.now()
    stale_before = now - STALE_CLAIM_AFTER
    with transaction.atomic():
        job = (
            WorkerJob.objects.select_for_update(skip_locked=True)
            .filter(
                models_ready_filter(now, stale_before),
            )
            .order_by("available_at", "created_at")
            .first()
        )
        if job is None:
            return None
        job.status = WorkerJob.STATUS_RUNNING
        job.attempts += 1
        job.claimed_by = worker_id
        job.claimed_at = now
        job.heartbeat_at = now
        job.last_error = ""
        job.save(
            update_fields=[
                "status",
                "attempts",
                "claimed_by",
                "claimed_at",
                "heartbeat_at",
                "last_error",
                "updated_at",
            ]
        )
        return job


def models_ready_filter(now: Any, stale_before: Any) -> Any:
    from django.db.models import Q

    return Q(status=WorkerJob.STATUS_QUEUED, available_at__lte=now) | Q(
        status=WorkerJob.STATUS_RUNNING, heartbeat_at__lt=stale_before
    )


def complete_job(job: WorkerJob, result: dict[str, Any] | None = None) -> None:
    job.status = WorkerJob.STATUS_SUCCEEDED
    job.result = result or {}
    job.finished_at = timezone.now()
    job.heartbeat_at = None
    job.save(update_fields=["status", "result", "finished_at", "heartbeat_at", "updated_at"])


def fail_job(job: WorkerJob, exc: Exception) -> None:
    now = timezone.now()
    job.last_error = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_LENGTH]
    job.heartbeat_at = None
    if job.attempts < job.max_attempts:
        job.status = WorkerJob.STATUS_QUEUED
        job.available_at = now + timedelta(seconds=min(3600, 2 ** min(job.attempts, 10)))
    else:
        job.status = WorkerJob.STATUS_FAILED
        job.finished_at = now
    job.save(
        update_fields=[
            "status",
            "available_at",
            "last_error",
            "heartbeat_at",
            "finished_at",
            "updated_at",
        ]
    )


def _run_cleanup(_: dict[str, Any]) -> dict[str, Any]:
    return {"purged": purge_stale_staged_attachments()}


def _run_expire_invitations(payload: dict[str, Any]) -> dict[str, Any]:
    from shop.models.fleet import Fleet

    fleet_id = payload.get("fleet_id")
    fleets = Fleet.objects.filter(pk=fleet_id) if fleet_id else Fleet.objects.all()
    expired = sum(expire_stale_pending_invitations(fleet) for fleet in fleets.iterator())
    return {"expired": expired}


def _run_import(payload: dict[str, Any]) -> dict[str, Any]:
    from shop.importers import CSVImporter, ImportContext
    from shop.models.fleet import Fleet

    fleet = Fleet.objects.get(pk=payload["fleet_id"])
    importer = CSVImporter()
    model = importer.resolve_model(payload["model_name"])
    records = importer.parse_csv_file(payload["csv_file"])
    result = importer.import_records(
        model,
        records,
        context=ImportContext(fleet=fleet, user=fleet.created_by),
        batch_size=int(payload.get("batch_size", 100)),
    )
    if result.has_errors:
        raise ValueError("Import failed validation: " + "; ".join(e.message for e in result.errors))
    return {"created": result.created_count, "model": result.model_label}


def _run_export(payload: dict[str, Any]) -> dict[str, Any]:
    from pathlib import Path

    from shop.exporters import export_fleet_to_excel
    from shop.models.fleet import Fleet

    fleet = Fleet.objects.get(pk=payload["fleet_id"])
    workbook = export_fleet_to_excel(fleet)
    output = Path(payload.get("output") or workbook.filename)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(workbook.content)
    return {"output": str(output), "fleet_id": str(fleet.pk)}


def _run_notification(payload: dict[str, Any]) -> dict[str, Any]:
    message = EmailMessage(
        subject=str(payload["subject"]),
        body=str(payload["body"]),
        from_email=payload.get("from_email"),
        to=list(payload["to"]),
    )
    sent = message.send(fail_silently=False)
    return {"sent": sent}


HANDLERS: dict[str, Callable[[dict[str, Any]], dict[str, Any]]] = {
    "cleanup_staged_attachments": _run_cleanup,
    "expire_invitations": _run_expire_invitations,
    "import_csv": _run_import,
    "export_fleet": _run_export,
    "notification": _run_notification,
}


def register_handler(kind: str, handler: Callable[[dict[str, Any]], dict[str, Any]]) -> None:
    """Register a future server-script handler during application startup."""
    if not kind or kind in HANDLERS:
        raise ValueError(f"Worker handler already registered or invalid: {kind!r}")
    HANDLERS[kind] = handler


def execute_job(job: WorkerJob) -> None:
    handler = HANDLERS.get(job.kind)
    if handler is None:
        raise ValueError(f"Unknown worker job kind: {job.kind}")
    complete_job(job, handler(job.payload))


def run_worker(*, worker_id: str | None = None, max_jobs: int = 0, max_seconds: int = 0) -> int:
    """Process a bounded number of jobs and stop cleanly when asked to shut down."""
    worker_id = worker_id or f"{socket.gethostname()}:{id(object())}"
    started = time.monotonic()
    processed = 0
    while (not max_jobs or processed < max_jobs) and (not max_seconds or time.monotonic() - started < max_seconds):
        job = claim_job(worker_id)
        if job is None:
            break
        try:
            execute_job(job)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Worker job %s failed", job.pk)
            fail_job(job, exc)
        processed += 1
    return processed
