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
EXTERNAL_CALLS = Counter(
    "open_car_fleet_external_calls_total",
    "External calls grouped by provider and feature.",
    ["provider", "feature", "outcome"],
    registry=metrics_registry,
)
EXTERNAL_CALL_DURATION = Histogram(
    "open_car_fleet_external_call_duration_seconds",
    "External call duration grouped by provider and feature.",
    ["provider", "feature", "outcome"],
    registry=metrics_registry,
)
WEB_VITALS = Histogram(
    "open_car_fleet_web_vital_seconds",
    "Browser Web Vital observations in seconds.",
    ["metric", "device_class"],
    registry=metrics_registry,
)
HEART_ACTIONS = Counter(
    "open_car_fleet_heart_actions_total",
    "Privacy-safe product action observations.",
    ["action", "outcome", "device_class"],
    registry=metrics_registry,
)
API_REQUESTS = Counter(
    "open_car_fleet_api_requests_total",
    "API requests grouped by bounded consumer class.",
    ["service", "environment", "route", "method", "status_class", "consumer_class", "release"],
    registry=metrics_registry,
)
API_TIME_TO_FIRST_CALL = Histogram(
    "open_car_fleet_api_time_to_first_call_seconds",
    "Browser-reported time to first API call.",
    ["consumer_class", "device_class"],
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
WEB_VITAL_NAMES = frozenset({"LCP", "INP", "CLS", "TTFB", "FCP"})
HEART_ACTION_NAMES = frozenset(
    {"sign_in", "fleet_selection", "work_job_completion", "report_completion", "attachment_upload"}
)
HEART_OUTCOMES = frozenset({"attempt", "success"})
DEVICE_CLASSES = frozenset({"mobile", "desktop"})
CONSUMER_CLASSES = frozenset({"browser", "integration", "unknown"})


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


def record_external_call(provider: str, feature: str, outcome: str, duration: float) -> None:
    allowed = {"success", "error"}
    if (
        not provider.isascii()
        or not provider.replace("_", "").isalnum()
        or len(provider) > 32
        or not feature.isascii()
        or not feature.replace("_", "").isalnum()
        or len(feature) > 64
        or outcome not in allowed
        or duration < 0
    ):
        raise ValueError("invalid external call metric")
    labels = {"provider": provider, "feature": feature, "outcome": outcome}
    EXTERNAL_CALLS.labels(**labels).inc()
    EXTERNAL_CALL_DURATION.labels(**labels).observe(duration)


def record_web_vital(metric: str, value: float, device_class: str) -> None:
    if metric not in WEB_VITAL_NAMES or device_class not in DEVICE_CLASSES:
        raise ValueError("invalid web vital")
    if not 0 <= value <= 600:
        raise ValueError("web vital value is out of range")
    WEB_VITALS.labels(metric=metric, device_class=device_class).observe(value)


def record_heart_action(action: str, outcome: str, device_class: str) -> None:
    if action not in HEART_ACTION_NAMES or outcome not in HEART_OUTCOMES or device_class not in DEVICE_CLASSES:
        raise ValueError("invalid HEART action")
    HEART_ACTIONS.labels(action=action, outcome=outcome, device_class=device_class).inc()


def record_api_time_to_first_call(value: float, consumer_class: str, device_class: str) -> None:
    if consumer_class not in CONSUMER_CLASSES or device_class not in DEVICE_CLASSES:
        raise ValueError("invalid API consumer")
    if not 0 <= value <= 3600:
        raise ValueError("API TTFC value is out of range")
    API_TIME_TO_FIRST_CALL.labels(consumer_class=consumer_class, device_class=device_class).observe(value)


def _consumer_class(request: HttpRequest) -> str:
    value = request.headers.get("X-API-Consumer", "browser")
    return value if value in CONSUMER_CLASSES else "unknown"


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
    if route.startswith("api/") or request.path.startswith("/api/"):
        API_REQUESTS.labels(
            service=SERVICE,
            environment=ENVIRONMENT,
            route=route,
            method=method,
            status_class=status_class,
            consumer_class=_consumer_class(request),
            release=RELEASE,
        ).inc()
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
