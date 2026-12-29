from django.core.cache import caches
from django.db import connection
from django.db.utils import OperationalError
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.http import require_GET
from prometheus_client import CONTENT_TYPE_LATEST, CollectorRegistry, Gauge, generate_latest
from redis.exceptions import RedisError

metrics_registry = CollectorRegistry()
Gauge(
    "open_car_fleet_build_info",
    "Build information for the Open Car Fleet application.",
    ["service"],
    registry=metrics_registry,
).labels(service="web").set(1)


@require_GET
def liveness(request: HttpRequest) -> JsonResponse:
    return JsonResponse({"status": "ok"})


@require_GET
def readiness(request: HttpRequest) -> JsonResponse:
    checks: dict[str, str] = {}

    try:
        connection.ensure_connection()
        checks["database"] = "ok"
    except OperationalError:
        checks["database"] = "unavailable"

    try:
        cache = caches["ratelimit"]
        cache.set("open-car-fleet:healthcheck", "ok", timeout=5)
        cache.delete("open-car-fleet:healthcheck")
        checks["cache"] = "ok"
    except (ConnectionError, RedisError, TimeoutError):
        checks["cache"] = "unavailable"

    if all(value == "ok" for value in checks.values()):
        return JsonResponse({"status": "ok"})
    return JsonResponse({"status": "unavailable"}, status=503)


@require_GET
def metrics(request: HttpRequest) -> HttpResponse:
    return HttpResponse(generate_latest(metrics_registry), content_type=CONTENT_TYPE_LATEST)
