#!/usr/bin/env bash
set -euo pipefail

BASE_URL=""
EVIDENCE=""
MODE="shadow"
METRICS_OUTPUT=""

usage() {
    printf '%s\n' \
        'Usage: scripts/cutover-verify.sh --base-url <Tailscale HTTPS URL> --evidence <JSON> [options]' \
        '  --mode shadow|react|django       Expected route owner (default: shadow)' \
        '  --prometheus-output <path>       Write private gate metrics for node-exporter'
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --base-url) BASE_URL="${2:-}"; shift 2 ;;
        --evidence) EVIDENCE="${2:-}"; shift 2 ;;
        --mode) MODE="${2:-}"; shift 2 ;;
        --prometheus-output) METRICS_OUTPUT="${2:-}"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 2 ;;
    esac
done

if [[ -z "$BASE_URL" || -z "$EVIDENCE" ]]; then
    echo "--base-url and --evidence are required" >&2
    exit 2
fi
case "$MODE" in
    shadow|react) expected_header="$MODE" ;;
    django) expected_header="django" ;;
    *) echo "--mode must be shadow, react, or django" >&2; exit 2 ;;
esac

"$(dirname "$0")/post-deploy-smoke.sh" --base-url "$BASE_URL"
header="$(
    curl --fail --silent --show-error --location --max-time 15 --head "$BASE_URL" |
        awk -F': ' 'tolower($1) == "x-open-car-fleet-cutover" {gsub("\r", "", $2); print tolower($2); exit}'
)"
if [[ "$header" != "$expected_header" ]]; then
    echo "cutover route mismatch: expected $expected_header, got ${header:-missing}" >&2
    exit 1
fi

gate_args=(--evidence "$EVIDENCE")
if [[ -n "$METRICS_OUTPUT" ]]; then
    gate_args+=(--prometheus-output "$METRICS_OUTPUT")
fi
python3 "$(dirname "$0")/cutover-gate.py" "${gate_args[@]}"
