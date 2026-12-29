import json
import signal
import time
import uuid
from typing import Any

from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from shop.models.worker_job import WorkerJob
from shop.services.worker import enqueue_job, enqueue_periodic_jobs, run_worker


class Command(BaseCommand):
    help = "Run the durable database-backed worker, or inspect/enqueue jobs."

    def add_arguments(self, parser: Any) -> None:
        parser.add_argument("--once", action="store_true", help="Process available jobs and exit.")
        parser.add_argument("--max-jobs", type=int, default=0, help="Stop after this many jobs (0 means no limit).")
        parser.add_argument(
            "--max-seconds", type=int, default=0, help="Stop after this many seconds (0 means no limit)."
        )
        parser.add_argument("--poll-seconds", type=float, default=2.0, help="Delay between polls when daemonized.")
        parser.add_argument("--worker-id", default=None)
        parser.add_argument("--enqueue", metavar="KIND", help="Enqueue a job instead of running the worker.")
        parser.add_argument("--payload", default="{}", help="JSON payload for --enqueue.")
        parser.add_argument("--idempotency-key")
        parser.add_argument("--list", action="store_true", dest="list_jobs", help="List recent jobs and exit.")
        parser.add_argument("--retry-failed", action="store_true", help="Requeue failed jobs before running.")

    def handle(self, *args: Any, **options: Any) -> None:
        if options["list_jobs"]:
            for job in WorkerJob.objects.order_by("-created_at")[:50]:
                self.stdout.write(f"{job.pk} {job.status:<10} {job.kind} attempts={job.attempts}")
            return
        if options["enqueue"]:
            try:
                payload = json.loads(options["payload"])
            except json.JSONDecodeError as exc:
                raise CommandError(f"Invalid JSON payload: {exc}") from exc
            if not isinstance(payload, dict):
                raise CommandError("Job payload must be a JSON object.")
            job = enqueue_job(options["enqueue"], payload, idempotency_key=options["idempotency_key"])
            self.stdout.write(self.style.SUCCESS(str(job.pk)))
            return
        if options["retry_failed"]:
            count = WorkerJob.objects.filter(status=WorkerJob.STATUS_FAILED).update(
                status=WorkerJob.STATUS_QUEUED,
                available_at=timezone.now(),
                finished_at=None,
                last_error="",
            )
            self.stdout.write(f"Requeued {count} failed job(s).")

        stopping = False

        def stop(*_: Any) -> None:
            nonlocal stopping
            stopping = True

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGINT, stop)
        worker_id = options["worker_id"] or f"manage-worker-{uuid.uuid4()}"
        processed = 0
        started = time.monotonic()
        while not stopping:
            enqueue_periodic_jobs()
            limit = options["max_jobs"] - processed if options["max_jobs"] else 0
            remaining = (
                max(0, options["max_seconds"] - int(time.monotonic() - started)) if options["max_seconds"] else 0
            )
            if options["max_seconds"] and remaining == 0:
                break
            processed += run_worker(
                worker_id=worker_id,
                max_jobs=limit,
                max_seconds=remaining,
            )
            if options["once"] or (options["max_jobs"] and processed >= options["max_jobs"]):
                break
            time.sleep(options["poll_seconds"])
        self.stdout.write(self.style.SUCCESS(f"Processed {processed} job(s)."))
