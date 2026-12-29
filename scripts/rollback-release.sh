#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/open-car-fleet}"
COMPOSE_FILE="${COMPOSE_FILE:-$APP_DIR/docker-compose.prod.yml}"
MONITORING_ENV="${MONITORING_ENV:-$APP_DIR/src/.env.monitoring}"
ARCHIVE=""

usage() {
    printf '%s\n' \
        "Usage: rollback-release.sh --archive <previous-release.tar.gz>" \
        "Environment: APP_DIR, COMPOSE_FILE, MONITORING_ENV"
}

while [[ $# -gt 0 ]]; do
    case "$1" in
        --archive) ARCHIVE="${2:-}"; shift 2 ;;
        -h|--help) usage; exit 0 ;;
        *) echo "Unknown argument: $1" >&2; usage >&2; exit 1 ;;
    esac
done

if [[ -z "$ARCHIVE" || ! -f "$ARCHIVE" ]]; then
    echo "A readable --archive is required." >&2
    exit 1
fi
if [[ ! -f "$COMPOSE_FILE" ]]; then
    echo "Compose file not found: $COMPOSE_FILE" >&2
    exit 1
fi

# Back up persistent state before changing only the application release.
APP_DIR="$APP_DIR" "$APP_DIR/scripts/backup-database.sh"
APP_DIR="$APP_DIR" "$APP_DIR/scripts/backup-media.sh"

tar tzf "$ARCHIVE" >/dev/null
docker compose --env-file "$MONITORING_ENV" \
    -f "$COMPOSE_FILE" -f "$APP_DIR/docker-compose.monitoring.yml" stop api django web worker
tar xzf "$ARCHIVE" --no-same-owner --overwrite -C "$APP_DIR"
docker compose --env-file "$MONITORING_ENV" \
    -f "$COMPOSE_FILE" -f "$APP_DIR/docker-compose.monitoring.yml" up -d --build \
    db cache api django worker web

echo "Previous application release restored; persistent database and media volumes were not removed."
