#!/usr/bin/env bash
set -euo pipefail

usage() {
    cat <<'EOF'
Usage: scripts/post-deploy-smoke.sh --base-url <Application HTTPS URL> [options]

Options:
  --grafana-url <URL>       Private Grafana URL to check
  --prometheus-url <URL>    Private Prometheus URL to check
  --alertmanager-url <URL> Private Alertmanager URL to check
  --metrics-url <URL>      Separate private application metrics URL to check
  --public-application    Check telemetry authentication and reject public metrics
EOF
}

BASE_URL=""
GRAFANA_URL=""
PROMETHEUS_URL=""
ALERTMANAGER_URL=""
METRICS_URL=""
PUBLIC_APPLICATION=false

while [[ $# -gt 0 ]]; do
    case "$1" in
        --base-url) BASE_URL="${2:-}"; shift 2 ;;
        --grafana-url) GRAFANA_URL="${2:-}"; shift 2 ;;
        --prometheus-url) PROMETHEUS_URL="${2:-}"; shift 2 ;;
        --alertmanager-url) ALERTMANAGER_URL="${2:-}"; shift 2 ;;
        --metrics-url) METRICS_URL="${2:-}"; shift 2 ;;
        --public-application) PUBLIC_APPLICATION=true; shift ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
    esac
done

if [[ -z "$BASE_URL" ]]; then
    echo "--base-url is required" >&2
    exit 1
fi

python3 - "$BASE_URL" "$GRAFANA_URL" "$PROMETHEUS_URL" "$ALERTMANAGER_URL" "$METRICS_URL" <<'PY'
import ipaddress
import sys
from urllib.parse import urlparse

for value in sys.argv[1:]:
    if not value:
        continue
    parsed = urlparse(value)
    if parsed.scheme != "https" or not parsed.hostname:
        raise SystemExit(f"smoke URL must use HTTPS and include a hostname: {value}")
    host = parsed.hostname
    if host.endswith(".ts.net"):
        continue
    try:
        address = ipaddress.ip_address(host)
    except ValueError as error:
        raise SystemExit(f"smoke URL must use a Tailscale .ts.net host or private IP: {value}") from error
    if not (address.is_private or address in ipaddress.ip_network("100.64.0.0/10")):
        raise SystemExit(f"smoke URL host is not private or tailnet-only: {value}")
PY

TMP_ROOT="${SMOKE_TEMP_DIR:-/var/lib/open-car-fleet/tmp}"
mkdir -p "$TMP_ROOT"
TMP_DIR="$(mktemp -d "$TMP_ROOT/smoke.XXXXXXXX")"
trap 'rm -rf "$TMP_DIR"' EXIT

check_url() {
    local name="$1"
    local url="$2"
    curl --fail --silent --show-error --location --max-time 15 --output "$TMP_DIR/$name" "$url"
    printf 'smoke check passed: %s\n' "$name"
}

check_url "liveness" "${BASE_URL%/}/health/live/"
check_url "login" "${BASE_URL%/}/login/"
check_url "root" "${BASE_URL%/}/"
check_url "static" "${BASE_URL%/}/static/shop/css/layout.css"

if [[ "$PUBLIC_APPLICATION" == true ]]; then
    status="$(curl --silent --show-error --max-time 15 --output "$TMP_DIR/telemetry" --write-out '%{http_code}' "${BASE_URL%/}/api/v1/telemetry/vehicles/1HGCM82633A004352")"
    [[ "$status" == 401 ]] || { echo "Telemetry must return 401, got $status" >&2; exit 1; }
    python3 - "$TMP_DIR/telemetry" <<'PY'
import json
import sys
from pathlib import Path

error = json.loads(Path(sys.argv[1]).read_text()).get("error", {})
if error.get("code") != "invalid_authentication" or not isinstance(error.get("message"), str):
    raise SystemExit("Invalid telemetry authentication envelope")
PY
    for path in metrics grafana prometheus alertmanager loki monitoring; do
        status="$(curl --silent --show-error --max-time 15 --output /dev/null --write-out '%{http_code}' "${BASE_URL%/}/$path")"
        [[ "$status" == 404 || "$status" == 403 ]] || { echo "Public $path exposure check failed: $status" >&2; exit 1; }
    done
    echo "Public telemetry and monitoring isolation checks passed."
fi

# Detailed readiness is verified by internal Compose health checks. Metrics
# must use a separate private endpoint, never the public application gateway.
if [[ -n "$METRICS_URL" ]]; then
    check_url "metrics" "$METRICS_URL"
    grep -q "open_car_fleet_" "$TMP_DIR/metrics"
fi

if [[ -n "$GRAFANA_URL" ]]; then
    check_url "grafana" "${GRAFANA_URL%/}/api/health"
fi
if [[ -n "$PROMETHEUS_URL" ]]; then
    check_url "prometheus" "${PROMETHEUS_URL%/}/-/ready"
fi
if [[ -n "$ALERTMANAGER_URL" ]]; then
    check_url "alertmanager" "${ALERTMANAGER_URL%/}/-/ready"
fi

printf 'post-deploy smoke checks passed\n'
