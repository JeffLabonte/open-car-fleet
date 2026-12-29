#!/bin/bash
# Backup the PostgreSQL database from the running Docker Compose stack to
# /opt/backups/database. A new compressed dump is created only when the dump
# content has changed compared with the previous dump.
set -euo pipefail

BACKUP_DIR="/opt/backups/database"
METRICS_DIR="${BACKUP_METRICS_DIR:-/var/lib/node_exporter/textfile_collector}"
APP_DIR="${APP_DIR:-/opt/open-car-fleet}"
COMPOSE_FILE="${COMPOSE_FILE:-$APP_DIR/docker-compose.prod.yml}"
TEMP_ROOT="${BACKUP_TEMP_DIR:-/var/lib/open-car-fleet/tmp}"
mkdir -p "$TEMP_ROOT"
TEMP_DIR="$(mktemp -d "$TEMP_ROOT/database-backup.XXXXXXXX")"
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
        printf 'open_car_fleet_backup_success{backup="database"} %s\n' "$success"
        printf 'open_car_fleet_backup_last_run_timestamp_seconds{backup="database"} %s\n' "$timestamp"
        if [[ -n "$snapshot" && -f "$snapshot" ]]; then
            printf 'open_car_fleet_backup_last_success_timestamp_seconds{backup="database"} %s\n' "$(stat -c %Y "$snapshot")"
            printf 'open_car_fleet_backup_last_size_bytes{backup="database"} %s\n' "$(stat -c %s "$snapshot")"
        fi
    } > "$METRICS_DIR/open_car_fleet_backup_database.prom.tmp" 2>/dev/null &&
        mv "$METRICS_DIR/open_car_fleet_backup_database.prom.tmp" "$METRICS_DIR/open_car_fleet_backup_database.prom" 2>/dev/null || true
}

trap 'write_metrics "$BACKUP_SUCCESS" "$BACKUP_SNAPSHOT"; cleanup' EXIT

mkdir -p "$BACKUP_DIR"
mkdir -p "$METRICS_DIR" 2>/dev/null || true

TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
RAW_SQL="$TEMP_DIR/snapshot-$TIMESTAMP.sql"
NORMALIZED_SQL="$TEMP_DIR/snapshot-normalized.sql"
DUMP="$BACKUP_DIR/snapshot-$TIMESTAMP.sql.gz"

# Load credentials from the production env file on the host.
ENV_FILE="$APP_DIR/src/.env"
if [[ -f "$ENV_FILE" ]]; then
    # shellcheck source=/dev/null
    set -a
    # shellcheck source=/dev/null
    source "$ENV_FILE"
    set +a
fi

POSTGRES_USER="${POSTGRES_USER:-open_garage_user}"
POSTGRES_DB="${POSTGRES_DB:-open_garage}"

# Dump the raw SQL to a temp file.
docker compose -f "$COMPOSE_FILE" exec -T db \
    pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" > "$RAW_SQL"

# Normalize non-deterministic pg_dump restrict/unrestrict tokens before
# comparing hashes. The random token values change on every dump even when
# the data has not changed.
sed -E 's/^(\\restrict|\\unrestrict) .*/\1 DETERMINISTIC_TOKEN/' "$RAW_SQL" > "$NORMALIZED_SQL"

# Compute the hash of the normalized dump.
HASH="$(sha512sum "$NORMALIZED_SQL" | awk '{print $1}')"

# Compare with the most recent kept dump.
LATEST_DUMP="$(ls -1 "$BACKUP_DIR"/snapshot-*.sql.gz 2>/dev/null | sort | tail -n1 || true)"
if [[ -n "$LATEST_DUMP" ]]; then
    LATEST_NORMALIZED="$TEMP_DIR/latest-normalized.sql"
    zcat "$LATEST_DUMP" | sed -E 's/^(\\restrict|\\unrestrict) .*/\1 DETERMINISTIC_TOKEN/' > "$LATEST_NORMALIZED"
    LATEST_HASH="$(sha512sum "$LATEST_NORMALIZED" | awk '{print $1}')"
    if [[ "$LATEST_HASH" == "$HASH" ]]; then
        echo "$(date -Iseconds) database: no changes since $(basename "$LATEST_DUMP"). Skipping."
        BACKUP_SUCCESS=1
        BACKUP_SNAPSHOT="$LATEST_DUMP"
        exit 0
    fi
fi

# Keep the new dump (compressed deterministically).
gzip -n -c "$RAW_SQL" > "$DUMP"
echo "$(date -Iseconds) database: created $DUMP"
BACKUP_SUCCESS=1
BACKUP_SNAPSHOT="$DUMP"

# Retain only the 10 most recent dumps.
cd "$BACKUP_DIR"
ls -1 snapshot-*.sql.gz 2>/dev/null | sort | head -n -10 | xargs -r rm -f
