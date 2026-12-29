import logging
import os
import time
from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram

metrics_registry = CollectorRegistry()
request_logger = logging.getLogger("request")

SERVICE = "web"
ENVIRONMENT = os.environ.get("ENVIRONMENT", "development" if settings.DEBUG else "production")
RELEASE = os.environ.get("RELEASE", "unknown")

HTTP_REQUESTS = Counter(
    "open_car_fleet_http_requests_total",
    "Total HTTP requests handled by the Django service.",
    ["service", "environment", "route", "method", "status_class", "outcome", "release"],
    registry=metrics_registry,
)
HTTP_REQUEST_DURATION = Histogram(
    "open_car_fleet_http_request_duration_seconds",
    "HTTP request duration in seconds.",
    ["service", "environment", "route", "method", "status_class", "outcome", "release"],
    registry=metrics_registry,
)
HTTP_EXCEPTIONS = Counter(
    "open_car_fleet_http_exceptions_total",
    "Total unhandled HTTP exceptions.",
    ["service", "environment", "route", "method", "release"],
    registry=metrics_registry,
)
IMPLICIT_INVALID_RESPONSES = Counter(
    "open_car_fleet_http_implicit_invalid_total",
    "HTTP 2xx responses explicitly marked as semantically invalid.",
    ["service", "environment", "route", "method", "release"],
    registry=metrics_registry,
)
POLICY_VIOLATIONS = Counter(
    "open_car_fleet_policy_violations_total",
    "Application policy or SLO violations.",
    ["service", "environment", "policy", "release"],
    registry=metrics_registry,
)
BUILD_INFO = Gauge(
    "open_car_fleet_build_info",
    "Build information for the Open Car Fleet application.",
    ["service"],
    registry=metrics_registry,
)
BUILD_INFO.labels(service=SERVICE).set(1)

_OUTCOMES = frozenset({"success", "client_error", "explicit_error", "implicit_invalid", "policy_violation"})


def route_label(request: HttpRequest) -> str:
    route = getattr(getattr(request, "resolver_match", None), "route", None)
    return route or "unmatched"


def mark_implicit_invalid(response: HttpResponse) -> HttpResponse:
    response.metrics_outcome = "implicit_invalid"
    return response


def record_policy_violation(policy: str) -> None:
    if not policy or len(policy) > 64 or not policy.replace("_", "").isalnum():
        raise ValueError("policy must be a short alphanumeric identifier")
    POLICY_VIOLATIONS.labels(
        service=SERVICE,
        environment=ENVIRONMENT,
        policy=policy,
        release=RELEASE,
    ).inc()


def _status_class(status_code: int) -> str:
    return f"{status_code // 100}xx" if 100 <= status_code < 600 else "other"


def _outcome(response: HttpResponse) -> str:
    explicit = getattr(response, "metrics_outcome", "")
    if explicit in _OUTCOMES:
        return explicit
    if response.status_code >= 500:
        return "explicit_error"
    if response.status_code >= 400:
        return "client_error"
    return "success"


def observe_request(request: HttpRequest, response: HttpResponse, duration: float) -> None:
    route = route_label(request)
    method = request.method
    status_class = _status_class(response.status_code)
    outcome = _outcome(response)
    labels = {
        "service": SERVICE,
        "environment": ENVIRONMENT,
        "route": route,
        "method": method,
        "status_class": status_class,
        "outcome": outcome,
        "release": RELEASE,
    }
    HTTP_REQUESTS.labels(**labels).inc()
    HTTP_REQUEST_DURATION.labels(**labels).observe(duration)
    if outcome == "implicit_invalid":
        IMPLICIT_INVALID_RESPONSES.labels(
            service=SERVICE,
            environment=ENVIRONMENT,
            route=route,
            method=method,
            release=RELEASE,
        ).inc()
    request_logger.info(
        "request_completed",
        extra={
            "structured": {
                "event": "request_completed",
                "request_id": getattr(request, "correlation_id", ""),
                "route": route,
                "method": method,
                "status": response.status_code,
                "status_class": status_class,
                "duration_ms": round(duration * 1000, 3),
                "outcome": outcome,
                "release": RELEASE,
            }
        },
    )


class MetricsMiddleware:
    def __init__(self, get_response: Callable[[HttpRequest], HttpResponse]) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        started = time.perf_counter()
        try:
            response = self.get_response(request)
        except Exception:
            route = route_label(request)
            HTTP_EXCEPTIONS.labels(
                service=SERVICE,
                environment=ENVIRONMENT,
                route=route,
                method=request.method,
                release=RELEASE,
            ).inc()
            request_logger.info(
                "request_completed",
                extra={
                    "structured": {
                        "event": "request_completed",
                        "request_id": getattr(request, "correlation_id", ""),
                        "route": route,
                        "method": request.method,
                        "status": 500,
                        "status_class": "5xx",
                        "duration_ms": round((time.perf_counter() - started) * 1000, 3),
                        "outcome": "explicit_error",
                        "release": RELEASE,
                    }
                },
            )
            raise
        observe_request(request, response, time.perf_counter() - started)
        return response
