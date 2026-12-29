from datetime import timedelta

import pytest
from django.utils import timezone

from shop.models.worker_job import WorkerJob
from shop.services.worker import claim_job, enqueue_job, fail_job, run_worker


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
