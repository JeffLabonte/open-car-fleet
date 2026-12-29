#!/usr/bin/env bash
set -euo pipefail

BASE_URL=""
ROLLBACK_OF=""
LEDGER="/var/lib/open-car-fleet/deployments.jsonl"
SERVICE="open-car-fleet"
RELEASE="rollback"
COMMIT_SHA="unknown"
FIRST_COMMIT_AT=""
INCIDENT_ID=""

while [[ $# -gt 0 ]]; do
    case "$1" in
        --base-url) BASE_URL="${2:-}"; shift 2 ;;
        --rollback-of) ROLLBACK_OF="${2:-}"; shift 2 ;;
        --ledger) LEDGER="${2:-}"; shift 2 ;;
        --service) SERVICE="${2:-}"; shift 2 ;;
        --release) RELEASE="${2:-}"; shift 2 ;;
        --commit-sha) COMMIT_SHA="${2:-}"; shift 2 ;;
        --first-commit-at) FIRST_COMMIT_AT="${2:-}"; shift 2 ;;
        --incident-id) INCIDENT_ID="${2:-}"; shift 2 ;;
        -h|--help)
            printf '%s\n' 'Usage: scripts/rollback-verify.sh --base-url <Tailscale HTTPS URL> --rollback-of <deployment-id> [options]'
            exit 0
            ;;
        *) echo "Unknown argument: $1" >&2; exit 1 ;;
    esac
done

if [[ -z "$BASE_URL" || -z "$ROLLBACK_OF" ]]; then
    echo "--base-url and --rollback-of are required" >&2
    exit 1
fi

"$(dirname "$0")/post-deploy-smoke.sh" --base-url "$BASE_URL"
NOW="$(date --iso-8601=seconds)"
if [[ -z "$FIRST_COMMIT_AT" ]]; then
    FIRST_COMMIT_AT="$NOW"
fi

python3 "$(dirname "$0")/record-deployment.py" \
    --ledger "$LEDGER" append \
    --deployment-id "rollback-$(date +%s)" \
    --service "$SERVICE" \
    --environment production \
    --release "$RELEASE" \
    --commit-sha "$COMMIT_SHA" \
    --first-commit-at "$FIRST_COMMIT_AT" \
    --phase completed \
    --rollback \
    --rollback-reference "$ROLLBACK_OF" \
    --rollback-of "$ROLLBACK_OF" \
    --incident-id "$INCIDENT_ID" \
    --started-at "$NOW" \
    --live-at "$NOW" \
    --completed-at "$NOW" \
    --outcome success \
    --verification-result rollback-smoke
