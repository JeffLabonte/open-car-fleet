import json
import math

from django.http import HttpRequest, HttpResponse, JsonResponse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from shop.metrics import (
    record_api_time_to_first_call,
    record_heart_action,
    record_web_vital,
)


@require_POST
@csrf_protect
def ux_event(request: HttpRequest) -> HttpResponse:
    if len(request.body) > 4096:
        return JsonResponse({"error": "event too large"}, status=413)
    try:
        payload = json.loads(request.body)
    except (TypeError, ValueError):
        return JsonResponse({"error": "invalid JSON"}, status=400)
    if not isinstance(payload, dict):
        return JsonResponse({"error": "event must be an object"}, status=400)

    event_type = payload.get("type")
    device_class = payload.get("device_class")
    try:
        if event_type == "web_vital":
            record_web_vital(payload["metric"], _number(payload["value"]), device_class)
        elif event_type == "heart":
            record_heart_action(payload["action"], payload["outcome"], device_class)
        elif event_type == "api_ttfc":
            record_api_time_to_first_call(
                _number(payload["value"]),
                payload.get("consumer_class", "browser"),
                device_class,
            )
        else:
            raise ValueError("unknown event type")
    except (KeyError, TypeError, ValueError):
        return JsonResponse({"error": "invalid event"}, status=400)
    return HttpResponse(status=204)


def _number(value: object) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("value must be finite")
    return number
