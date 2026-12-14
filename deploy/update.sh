#!/usr/bin/env bash
# Upgrade (or re-apply) Marches:  ./update.sh 0.2.0   or   ./update.sh   (keeps current version)
# Takes a database backup first, then pulls, migrates and restarts.
set -euo pipefail
cd "$(dirname "$0")"
[[ -f .env ]] || { echo "No .env here; run ./install.sh first." >&2; exit 1; }

if [[ -n "${1:-}" ]]; then
  sed -i "s/^MARCHES_VERSION=.*/MARCHES_VERSION=${1#v}/" .env
fi
set -a
# shellcheck disable=SC1091
source .env
set +a
echo "==> Updating to Marches $MARCHES_VERSION"

docker compose pull --quiet
ts=$(date +%Y-%m-%d_%H%M)
if docker compose ps --status running --services | grep -qx marches-db; then
  echo "==> Pre-update backup: backups/marches-db-pre-$ts.dump"
  docker compose exec -T marches-db pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc > "backups/marches-db-pre-$ts.dump"
fi
docker compose up -d --wait marches-db marches-redis
docker compose --profile migrate run --rm marches-migrate
docker compose up -d --wait --remove-orphans
docker image prune -f --filter "label=org.opencontainers.image.source" >/dev/null || true
echo "==> Done. Rollback: ./update.sh <previous version>, then ./restore.sh backups/marches-db-pre-$ts.dump if a migration must be undone."
