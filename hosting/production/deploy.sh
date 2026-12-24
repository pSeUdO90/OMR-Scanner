#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd -- "$(dirname -- "$0")" && pwd)"
CONFIG="${OMR_PRODUCTION_CONFIG:-/etc/omr-production/production.env}"
[[ -r "$CONFIG" ]] || exit 2
export OMR_SOURCE_DIR=${OMR_SOURCE_DIR:-/srv/omr-source}
export OMR_DATA_DIR=${OMR_DATA_DIR:-/home/gvadmin/omr-production/data}
export OMR_LICENSE_FILE=${OMR_LICENSE_FILE:-/home/gvadmin/omr-production/license/MAC.md}
export OMR_BACKUP_DIR=${OMR_BACKUP_DIR:-/home/gvadmin/omr-production/backups}
export OMR_RELEASE_REF=${OMR_RELEASE_REF:?Set approved commit}
export OMR_DOMAIN=${OMR_DOMAIN:?Set domain}
export ACME_EMAIL=${ACME_EMAIL:?Set email}
: "${OMR_SOURCE_DIR:?}" "${OMR_DATA_DIR:?}" "${OMR_LICENSE_FILE:?}" "${OMR_RELEASE_REF:?}"
COMPOSE=(docker compose --project-name omr-production --env-file "$CONFIG" -f "$ROOT/compose.yaml")
[[ "$OMR_RELEASE_REF" =~ ^[0-9a-f]{40}$ ]] || exit 2
mkdir -p "$OMR_BACKUP_DIR"
[[ -d "$OMR_SOURCE_DIR/.git" && -f "$OMR_DATA_DIR/database/omr.db" && -f "$OMR_LICENSE_FILE" ]] || exit 2
STAMP=$(date -u +%Y%m%d-%H%M%S); BACKUP="$OMR_BACKUP_DIR/$STAMP"; mkdir -m 700 -p "$BACKUP"
git -C "$OMR_SOURCE_DIR" fetch --quiet origin "$OMR_RELEASE_REF"
git -C "$OMR_SOURCE_DIR" checkout --detach --quiet "$OMR_RELEASE_REF"
"${COMPOSE[@]}" config --quiet
python3 "$ROOT/backup.py" "$OMR_DATA_DIR" "$BACKUP/data"
"${COMPOSE[@]}" build --pull app
"${COMPOSE[@]}" up -d app
for _ in $(seq 1 60); do "${COMPOSE[@]}" exec -T app python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/ready',timeout=4)" >/dev/null 2>&1 && break; sleep 2; done
"${COMPOSE[@]}" exec -T app python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/ready',timeout=4)"
"${COMPOSE[@]}" ps
