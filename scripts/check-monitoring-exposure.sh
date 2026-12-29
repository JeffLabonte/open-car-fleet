#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
COMPOSE_FILES=(
  -f "${REPO_ROOT}/docker-compose.prod.yml"
  -f "${REPO_ROOT}/docker-compose.monitoring.yml"
)
CHECK_LISTENERS=false
CHECK_TAILSCALE=false

usage() {
  cat <<'EOF'
Usage: scripts/check-monitoring-exposure.sh [options]

Validate that production and monitoring services do not publish monitoring
ports to public host interfaces.

Options:
  --check-listeners   Inspect active TCP listeners with ss.
  --check-tailscale   Require tailscale serve status to be available and
                      reject an active Tailscale Funnel configuration.
EOF
}

for argument in "$@"; do
  case "$argument" in
    --check-listeners) CHECK_LISTENERS=true ;;
    --check-tailscale) CHECK_TAILSCALE=true ;;
    --help|-h) usage; exit 0 ;;
    *) echo "Unknown option: $argument" >&2; usage >&2; exit 2 ;;
  esac
done

CONFIG_FILE="$(mktemp)"
trap 'rm -f "$CONFIG_FILE"' EXIT
CONFIG_FORMAT=""

# Compose interpolation is validated with a non-secret placeholder. Ansible
# supplies the real value from src/.env.monitoring during deployment.
export GRAFANA_ADMIN_PASSWORD="${GRAFANA_ADMIN_PASSWORD:-validation-only}"

if command -v docker >/dev/null 2>&1 && docker compose "${COMPOSE_FILES[@]}" config --format json >"$CONFIG_FILE" 2>/dev/null; then
  CONFIG_FORMAT=json
elif command -v podman-compose >/dev/null 2>&1; then
  podman-compose "${COMPOSE_FILES[@]}" config >"$CONFIG_FILE"
  CONFIG_FORMAT=yaml
else
  echo "Error: docker compose or podman-compose is required to validate Compose bindings." >&2
  exit 1
fi

python3 - "$CONFIG_FILE" "$CONFIG_FORMAT" <<'PY'
import ipaddress
import json
import sys

from pathlib import Path

config_file = Path(sys.argv[1])
config_format = sys.argv[2]
if config_format == "json":
    config = json.loads(config_file.read_text())
else:
    import yaml

    config = yaml.safe_load(config_file.read_text())

monitoring_names = ("grafana", "prometheus", "alertmanager", "loki", "exporter", "monitoring")
monitoring_targets = {3000, 3100, 8000, 9090, 9093, 9100}
allowed_loopback = {"127.0.0.1", "::1", "localhost"}


def is_tailnet_address(value):
    try:
        return ipaddress.ip_address(value) in ipaddress.ip_network("100.64.0.0/10")
    except ValueError:
        return False


def is_allowed_host(value):
    return value in allowed_loopback or is_tailnet_address(value)


for service_name, service in config.get("services", {}).items():
    service_is_monitoring = any(name in service_name.lower() for name in monitoring_names)
    for published in service.get("ports", []):
        if isinstance(published, str):
            parts = published.split(":")
            if len(parts) == 3:
                host_ip, _, target = parts
            elif len(parts) == 2:
                host_ip = ""
                _, target = parts
            else:
                raise SystemExit(f"Unsupported Compose port format: {published}")
        else:
            host_ip = published.get("host_ip") or ""
            target = published["target"]
        target = int(target)
        if service_is_monitoring or target in monitoring_targets:
            if not is_allowed_host(host_ip):
                raise SystemExit(
                    f"Public monitoring binding rejected: {service_name} "
                    f"{host_ip or '*'} -> {target}"
                )

monitoring_network = config.get("networks", {}).get("monitoring-network")
if monitoring_network and not monitoring_network.get("internal", False):
    raise SystemExit("monitoring-network must be declared internal")

print("Compose monitoring exposure check passed.")
PY

if [[ "$CHECK_LISTENERS" == true ]]; then
  if ! command -v ss >/dev/null 2>&1; then
    echo "Error: ss is required with --check-listeners." >&2
    exit 1
  fi

  while read -r address; do
    host="${address%:*}"
    port="${address##*:}"
    case "$port" in
      3000|3100|8000|9090|9093|9100)
        if [[ "$host" == "0.0.0.0" || "$host" == "::" || "$host" == "*" ]]; then
          echo "Public listener rejected: ${address}" >&2
          exit 1
        fi
        ;;
    esac
  done < <(ss -H -ltn | awk '{print $4}')
  echo "Active listener exposure check passed."
fi

if [[ "$CHECK_TAILSCALE" == true ]]; then
  if ! command -v tailscale >/dev/null 2>&1; then
    echo "Error: tailscale is required with --check-tailscale." >&2
    exit 1
  fi
  tailscale serve status >/dev/null
  if tailscale funnel status 2>/dev/null | grep -Eiq 'enabled|https?://'; then
    echo "Tailscale Funnel must not be enabled for monitoring." >&2
    exit 1
  fi
  echo "Tailscale Serve-only check passed."
fi
