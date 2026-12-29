from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from django.utils import timezone

from shop.models.fleet import Fleet
from shop.models.user import ShopUser
from shop.models.worker_job import WorkerJob
from shop.services import worker
from shop.services.worker import (
    HANDLERS,
    claim_job,
    complete_job,
    enqueue_job,
    enqueue_periodic_jobs,
    execute_job,
    fail_job,
    register_handler,
    run_worker,
)


@pytest.mark.django_db
def test_enqueue_is_idempotent_and_worker_completes_cleanup(monkeypatch):
    monkeypatch.setattr("shop.services.worker.purge_stale_staged_attachments", lambda: 3)
    first = enqueue_job("cleanup_staged_attachments", idempotency_key="cleanup:2026-12-29")
    second = enqueue_job("cleanup_staged_attachments", idempotency_key="cleanup:2026-12-29")

    assert first.pk == second.pk
    assert run_worker(max_jobs=1) == 1
    first.refresh_from_db()
    assert first.status == WorkerJob.STATUS_SUCCEEDED
    assert first.result == {"purged": 3}


@pytest.mark.django_db
def test_failed_job_requeues_with_backoff_until_attempt_limit():
    enqueue_job("unknown", max_attempts=2)
    claimed = claim_job("test-worker")
    assert claimed is not None
    fail_job(claimed, ValueError("temporary failure"))
    claimed.refresh_from_db()
    assert claimed.status == WorkerJob.STATUS_QUEUED
    assert claimed.available_at > timezone.now()
    assert claimed.last_error == "ValueError: temporary failure"

    claimed.status = WorkerJob.STATUS_RUNNING
    claimed.attempts = 2
    claimed.heartbeat_at = timezone.now() - timedelta(minutes=11)
    claimed.save(update_fields=["status", "attempts", "heartbeat_at"])
    reclaimed = claim_job("test-worker")
    assert reclaimed is not None
    fail_job(reclaimed, ValueError("permanent failure"))
    reclaimed.refresh_from_db()
    assert reclaimed.status == WorkerJob.STATUS_FAILED


@pytest.mark.django_db
def test_enqueue_without_idempotency_and_periodic_jobs_are_available():
    plain = enqueue_job("plain", payload={"value": 1}, max_attempts=3)
    assert plain.payload == {"value": 1}
    assert plain.max_attempts == 3

    enqueue_periodic_jobs()
    assert WorkerJob.objects.filter(kind="cleanup_staged_attachments").count() == 1
    assert WorkerJob.objects.filter(kind="expire_invitations").count() == 1
    enqueue_periodic_jobs()
    assert WorkerJob.objects.filter(kind="cleanup_staged_attachments").count() == 1


@pytest.mark.django_db
def test_claim_job_returns_none_and_reclaims_stale_running_job():
    assert claim_job("idle-worker") is None
    job = WorkerJob.objects.create(
        kind="stale",
        status=WorkerJob.STATUS_RUNNING,
        claimed_by="old-worker",
        claimed_at=timezone.now() - timedelta(minutes=11),
        heartbeat_at=timezone.now() - timedelta(minutes=11),
    )

    claimed = claim_job("new-worker")

    assert claimed is not None
    assert claimed.pk == job.pk
    assert claimed.status == WorkerJob.STATUS_RUNNING
    assert claimed.attempts == 1
    assert claimed.claimed_by == "new-worker"
    assert claimed.heartbeat_at is not None
    assert claimed.last_error == ""


@pytest.mark.django_db
def test_complete_job_defaults_empty_result_and_model_string():
    job = WorkerJob.objects.create(kind="complete", result={"old": True}, heartbeat_at=timezone.now())

    complete_job(job)
    job.refresh_from_db()

    assert job.result == {}
    assert job.heartbeat_at is None
    assert str(job) == f"complete ({WorkerJob.STATUS_SUCCEEDED})"


@pytest.mark.django_db
def test_fail_job_caps_retry_backoff():
    job = WorkerJob.objects.create(kind="retry", attempts=10, max_attempts=11)
    before = timezone.now()

    fail_job(job, RuntimeError("retry later"))
    job.refresh_from_db()

    assert job.status == WorkerJob.STATUS_QUEUED
    assert job.available_at >= before + timedelta(seconds=1024)
    assert job.last_error == "RuntimeError: retry later"


@pytest.mark.django_db
def test_expire_handler_supports_specific_and_all_fleets(monkeypatch):
    owner = ShopUser.objects.create_user(username="worker-owner", email="worker-owner@example.com")
    first = Fleet.objects.create(name="First worker fleet", created_by=owner)
    second = Fleet.objects.create(name="Second worker fleet", created_by=owner)
    calls = []

    monkeypatch.setattr(worker, "expire_stale_pending_invitations", lambda fleet: calls.append(fleet.pk) or 2)

    assert worker._run_expire_invitations({"fleet_id": str(first.pk)}) == {"expired": 2}
    assert worker._run_expire_invitations({}) == {"expired": 4}
    assert calls == [first.pk, first.pk, second.pk]


@pytest.mark.django_db
def test_import_handler_returns_created_count_and_raises_validation_error(monkeypatch):
    owner = ShopUser.objects.create_user(username="import-owner", email="import-owner@example.com")
    fleet = Fleet.objects.create(name="Import worker fleet", created_by=owner)
    contexts = []

    class FakeImporter:
        def resolve_model(self, name):
            assert name == "Car"
            return "resolved-model"

        def parse_csv_file(self, filename):
            assert filename == "cars.csv"
            return ["record"]

        def import_records(self, model, records, *, context, batch_size):
            contexts.append((model, records, context, batch_size))
            return SimpleNamespace(has_errors=False, created_count=3, model_label="Car")

    monkeypatch.setattr("shop.importers.CSVImporter", FakeImporter)
    result = worker._run_import(
        {"fleet_id": str(fleet.pk), "model_name": "Car", "csv_file": "cars.csv", "batch_size": 7}
    )

    assert result == {"created": 3, "model": "Car"}
    assert contexts[0][2].fleet == fleet
    assert contexts[0][2].user == owner
    assert contexts[0][3] == 7

    class FailingImporter(FakeImporter):
        def import_records(self, *args, **kwargs):
            return SimpleNamespace(
                has_errors=True,
                errors=[SimpleNamespace(message="bad row"), SimpleNamespace(message="missing VIN")],
            )

    monkeypatch.setattr("shop.importers.CSVImporter", FailingImporter)
    with pytest.raises(ValueError, match="bad row; missing VIN"):
        worker._run_import({"fleet_id": str(fleet.pk), "model_name": "Car", "csv_file": "cars.csv"})


def test_export_and_notification_handlers(monkeypatch):
    workbook = SimpleNamespace(filename="fleet.xlsx", content=b"excel")
    fleet = SimpleNamespace(pk="fleet-id")
    monkeypatch.setattr("shop.models.fleet.Fleet.objects", Mock(get=Mock(return_value=fleet)))
    monkeypatch.setattr("shop.exporters.export_fleet_to_excel", Mock(return_value=workbook))
    writes = []
    monkeypatch.setattr("pathlib.Path.write_bytes", lambda path, content: writes.append((str(path), content)))

    assert worker._run_export({"fleet_id": "fleet-id", "output": "reports/fleet.xlsx"}) == {
        "output": "reports/fleet.xlsx",
        "fleet_id": "fleet-id",
    }
    assert writes == [("reports/fleet.xlsx", b"excel")]

    message = Mock()
    message.send.return_value = 1
    monkeypatch.setattr("shop.services.worker.EmailMessage", Mock(return_value=message))
    assert worker._run_notification({"subject": "Subject", "body": "Body", "to": ["a@example.com"]}) == {"sent": 1}
    message.send.assert_called_once_with(fail_silently=False)


def test_register_and_execute_handler_paths(monkeypatch):
    kind = "test-handler"
    handler = Mock(return_value={"handled": True})
    HANDLERS.pop(kind, None)
    register_handler(kind, handler)
    try:
        job = SimpleNamespace(kind=kind, payload={"input": 1})
        monkeypatch.setattr(worker, "complete_job", Mock())
        execute_job(job)
        handler.assert_called_once_with({"input": 1})
        worker.complete_job.assert_called_once_with(job, {"handled": True})
        with pytest.raises(ValueError, match="already registered"):
            register_handler(kind, handler)
        with pytest.raises(ValueError, match="invalid"):
            register_handler("", handler)
        with pytest.raises(ValueError, match="Unknown worker job kind"):
            execute_job(SimpleNamespace(kind="missing", payload={}))
    finally:
        HANDLERS.pop(kind, None)


@pytest.mark.django_db
def test_run_worker_stops_when_empty_and_marks_handler_errors(monkeypatch):
    assert run_worker(worker_id="empty-worker", max_seconds=1) == 0
    job = enqueue_job("failing-handler")
    failing = Mock(side_effect=ValueError("handler failed"))
    monkeypatch.setitem(HANDLERS, "failing-handler", failing)

    assert run_worker(worker_id="error-worker", max_jobs=1) == 1
    job.refresh_from_db()
    assert job.status == WorkerJob.STATUS_QUEUED
    assert job.last_error == "ValueError: handler failed"
