#!/usr/bin/env bash
# Restore Marches from a backup:  ./restore.sh backups/marches-db-<ts>.dump [backups/marches-storage-<ts>.tar.gz]
# Replaces the current database (and uploads, if a storage archive is given). Asks before doing anything.
set -euo pipefail
cd "$(dirname "$0")"
dump=${1:?usage: ./restore.sh <db dump> [storage archive]}; archive=${2:-}
[[ -f "$dump" ]] || { echo "No such file: $dump" >&2; exit 1; }
set -a
# shellcheck disable=SC1091
source .env
set +a

read -r -p "This REPLACES the '$POSTGRES_DB' database${archive:+ and storage/} with $dump. Type 'restore' to continue: " ok
[[ "$ok" == "restore" ]] || { echo "Cancelled."; exit 1; }

app=(marches-api marches-worker marches-scheduler marches-discord-bot marches-frontend)
docker compose stop "${app[@]}"
docker compose up -d --wait marches-db
docker compose exec -T marches-db dropdb   -U "$POSTGRES_USER" --if-exists --force "$POSTGRES_DB"
docker compose exec -T marches-db createdb -U "$POSTGRES_USER" "$POSTGRES_DB"
docker compose exec -T marches-db pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner < "$dump"
if [[ -n "$archive" ]]; then
  SUDO=""; [[ $(id -u) -ne 0 ]] && SUDO="sudo"
  $SUDO find storage -mindepth 1 -delete
  $SUDO tar -xzf "$archive" -C storage
  $SUDO chown -R 10001:10001 storage
fi
docker compose --profile migrate run --rm marches-migrate
docker compose up -d --wait
echo "==> Restored from $dump"
