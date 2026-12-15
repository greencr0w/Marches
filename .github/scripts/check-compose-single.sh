#!/usr/bin/env bash
# Starts deploy/compose.single.yml with the environment block from docs/compose-quickstart.md, the way
# Komodo or Portainer would (one compose file + environment), then signs in as the admin it creates.
#
#   QUICKSTART_VERSION=edge .github/scripts/check-compose-single.sh   pull published images
#   QUICKSTART_VERSION=ci   .github/scripts/check-compose-single.sh   images already built locally
#   QUICKSTART_KEEP=1 ...                                              leave the stack running afterwards
#
# Only MARCHES_VERSION and PROXY_NETWORK are overridden (a scratch network stands in for SWAG's);
# every other value is used exactly as the doc gives it.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
doc="$root/docs/compose-quickstart.md"
version=${QUICKSTART_VERSION:-edge}
net=quickstart-proxy

envblock=$(awk '/<!-- quickstart:single-env:begin -->/{on=1;next} /<!-- quickstart:single-env:end -->/{on=0} on' "$doc" | sed '/^```/d')
[[ -n "$envblock" ]] || { echo "No single-file environment block found in $doc" >&2; exit 1; }
username=$(sed -n 's/^MARCHES_ADMIN_USER=//p' <<<"$envblock")
password=$(sed -n 's/^MARCHES_ADMIN_PASSWORD=//p' <<<"$envblock")
[[ -n "$username" && -n "$password" ]] || { echo "The block must set MARCHES_ADMIN_USER and MARCHES_ADMIN_PASSWORD" >&2; exit 1; }

work=$(mktemp -d)
cp "$root/deploy/compose.single.yml" "$work/compose.yaml"
{
  printf '%s\n' "$envblock" | grep -v '^\(MARCHES_VERSION\|PROXY_NETWORK\)='
  echo "MARCHES_VERSION=$version"
  echo "PROXY_NETWORK=$net"
} > "$work/.env"
dc() { docker compose -f "$work/compose.yaml" --env-file "$work/.env" "$@"; }
cleanup() {
  if [[ "${QUICKSTART_KEEP:-0}" == 1 ]]; then echo "QUICKSTART_KEEP=1: left running from $work"; return; fi
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  docker network rm "$net" >/dev/null 2>&1 || true
  sudo rm -rf "$work" 2>/dev/null || rm -rf "$work"
}
trap cleanup EXIT
docker network inspect "$net" >/dev/null 2>&1 || docker network create "$net" >/dev/null

echo "==> Starting compose.single.yml (version $version)"
dc config --quiet
[[ "$version" == ci ]] || dc pull --quiet
if ! dc up -d --wait; then
  dc ps -a; dc logs --tail 80; exit 1
fi

# The one-shot admin service must have finished cleanly.
admin_exit=$(docker inspect marches-admin --format '{{.State.Status}} {{.State.ExitCode}}')
dc logs marches-admin
[[ "$admin_exit" == "exited 0" ]] || { echo "marches-admin: $admin_exit" >&2; exit 1; }

echo "==> Signing in as $username (from the proxy network, as SWAG would)"
docker run --rm --network "$net" -e U="$username" -e P="$password" ghcr.io/greencr0w/marches-backend:"$version" python -c '
import json, os, sys, urllib.request
req = urllib.request.Request("http://marches-api:8000/api/auth/login", method="POST",
    data=json.dumps({"username": os.environ["U"], "password": os.environ["P"]}).encode(),
    headers={"Content-Type": "application/json", "Cookie": "marches_csrf=quickstart-check", "X-CSRF-Token": "quickstart-check"})
body = json.load(urllib.request.urlopen(req, timeout=10))
print(body)
sys.exit(0 if body["username"] == os.environ["U"] and body["is_superuser"] else 1)
'
docker run --rm --network "$net" ghcr.io/greencr0w/marches-frontend:"$version" wget -qO- http://marches-frontend:8080/ | grep -qi '<html' \
  || { echo "Frontend not reachable on the proxy network" >&2; exit 1; }

echo "==> Redeploy: the admin service must leave the existing account alone"
dc up -d --wait --force-recreate marches-admin >/dev/null 2>&1 || true
sleep 3
dc logs marches-admin | grep -q "already exists" || { dc logs marches-admin; echo "Second run didn't keep the account" >&2; exit 1; }
[[ "$(docker inspect marches-admin --format '{{.State.ExitCode}}')" == 0 ]] || { echo "Second admin run failed" >&2; exit 1; }

unhealthy=$(dc ps --format '{{.Service}} {{.Health}}' | grep -v ' healthy$' | grep -v ' $' || true)
[[ -z "$unhealthy" ]] || { echo "Not healthy: $unhealthy" >&2; exit 1; }
echo "==> compose.single.yml works: $username is a site admin."
