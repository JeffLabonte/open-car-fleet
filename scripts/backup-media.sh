#!/bin/bash
# Backup the Django media files from the running Docker volume to
# /opt/backups/media. A new tarball snapshot is created only when the content
# has changed compared with the previous snapshot.
set -euo pipefail

BACKUP_DIR="/opt/backups/media"
METRICS_DIR="${BACKUP_METRICS_DIR:-/var/lib/node_exporter/textfile_collector}"
APP_DIR="${APP_DIR:-/opt/open-car-fleet}"
COMPOSE_FILE="${COMPOSE_FILE:-$APP_DIR/docker-compose.prod.yml}"
TEMP_ROOT="${BACKUP_TEMP_DIR:-/var/lib/open-car-fleet/tmp}"
mkdir -p "$TEMP_ROOT"
TEMP_DIR="$(mktemp -d "$TEMP_ROOT/media-backup.XXXXXXXX")"
MEDIA_DIR="$TEMP_DIR/media"
MANIFEST="$TEMP_DIR/manifest.sha512"
BACKUP_SUCCESS=0
BACKUP_SNAPSHOT=""

cleanup() {
    rm -rf "$TEMP_DIR"
}
write_metrics() {
    local success="$1"
    local snapshot="$2"
    local timestamp
    timestamp="$(date +%s)"
    {
        printf 'open_car_fleet_backup_success{backup="media"} %s\n' "$success"
        printf 'open_car_fleet_backup_last_run_timestamp_seconds{backup="media"} %s\n' "$timestamp"
        if [[ -n "$snapshot" && -f "$snapshot" ]]; then
            printf 'open_car_fleet_backup_last_success_timestamp_seconds{backup="media"} %s\n' "$(stat -c %Y "$snapshot")"
            printf 'open_car_fleet_backup_last_size_bytes{backup="media"} %s\n' "$(stat -c %s "$snapshot")"
        fi
    } > "$METRICS_DIR/open_car_fleet_backup_media.prom.tmp" 2>/dev/null &&
        mv "$METRICS_DIR/open_car_fleet_backup_media.prom.tmp" "$METRICS_DIR/open_car_fleet_backup_media.prom" 2>/dev/null || true
}

trap 'write_metrics "$BACKUP_SUCCESS" "$BACKUP_SNAPSHOT"; cleanup' EXIT

mkdir -p "$BACKUP_DIR" "$MEDIA_DIR"
mkdir -p "$METRICS_DIR" 2>/dev/null || true

# Django owns the media volume; the React delivery container has no uploads.
docker compose -f "$COMPOSE_FILE" cp django:/app/src/media/. "$MEDIA_DIR/"

# Build a sorted sha512 manifest of every file, using paths relative to the
# media directory so temporary directory names do not affect comparison.
cd "$MEDIA_DIR"
find . -type f -exec sha512sum {} + | sort > "$MANIFEST"

# Compare with the most recent snapshot manifest.
LATEST_MANIFEST="$(ls -1 "$BACKUP_DIR"/manifest-*.sha512 2>/dev/null | sort | tail -n1 || true)"
if [[ -n "$LATEST_MANIFEST" ]] && diff -q "$LATEST_MANIFEST" "$MANIFEST" >/dev/null 2>&1; then
    echo "$(date -Iseconds) media: no changes since $(basename "$LATEST_MANIFEST"). Skipping."
    BACKUP_SUCCESS=1
    BACKUP_SNAPSHOT="$LATEST_MANIFEST"
    exit 0
fi

# Create a new snapshot.
TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
SNAPSHOT="$BACKUP_DIR/snapshot-$TIMESTAMP.tar.gz"
tar czf "$SNAPSHOT" -C "$MEDIA_DIR" .
cp "$MANIFEST" "$BACKUP_DIR/manifest-$TIMESTAMP.sha512"
echo "$(date -Iseconds) media: created $SNAPSHOT"
BACKUP_SUCCESS=1
BACKUP_SNAPSHOT="$SNAPSHOT"

# Retain only the 10 most recent snapshots + manifests.
cd "$BACKUP_DIR"
ls -1 snapshot-*.tar.gz 2>/dev/null | sort | head -n -10 | xargs -r rm -f
ls -1 manifest-*.sha512 2>/dev/null | sort | head -n -10 | xargs -r rm -f
