from django.core.cache import caches
from django.core.management.base import BaseCommand
from django.db import connection


class Command(BaseCommand):
    help = "Verify the worker's database and Redis dependencies."

    def handle(self, *args, **options):
        connection.ensure_connection()
        cache = caches["ratelimit"]
        cache.set("open-car-fleet:worker-healthcheck", "ok", timeout=5)
        if cache.get("open-car-fleet:worker-healthcheck") != "ok":
            raise RuntimeError("Redis health check failed")
        cache.delete("open-car-fleet:worker-healthcheck")
        self.stdout.write("worker dependencies ready")
