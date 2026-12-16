#!/usr/bin/env bash
# Runs the checked block of docs/compose-quickstart.md against a scratch copy of deploy/, then
# signs in as the admin it creates. Used by .github/workflows/quickstart.yml; runnable locally.
#
#   QUICKSTART_VERSION=edge .github/scripts/check-compose-quickstart.sh            pull published images
#   QUICKSTART_VERSION=ci SKIP_PULL=1 .github/scripts/check-compose-quickstart.sh  images already built locally
#   QUICKSTART_KEEP=1 ...                                                         leave the stack running afterwards
#
# The block's first line (export MARCHES_VERSION=...) is swapped for test settings: plain HTTP on
# 127.0.0.1:$PORT, so no domain, certificate or free 80/443 is needed. Every other line runs as written.
set -euo pipefail
root=$(cd "$(dirname "$0")/../.." && pwd)
doc="$root/docs/compose-quickstart.md"
version=${QUICKSTART_VERSION:-edge}
port=${QUICKSTART_PORT:-8088}

block=$(awk '/<!-- quickstart:check:begin -->/{on=1;next} /<!-- quickstart:check:end -->/{on=0} on' "$doc" | sed '/^```/d')
[[ -n "$block" ]] || { echo "No checked block found in $doc" >&2; exit 1; }
first=$(printf '%s\n' "$block" | grep -m1 -v '^\s*\(#\|$\)')
[[ "$first" == "export MARCHES_VERSION="* ]] || { echo "The checked block must start with 'export MARCHES_VERSION=...'" >&2; exit 1; }

# Admin name and password, read from the doc's create-admin line so the sign-in test follows the doc.
admin_line=$(printf '%s\n' "$block" | grep 'create-admin')
password=$(sed -n "s/^printf '%s\\\\n' '\\([^']*\\)'.*/\\1/p" <<<"$admin_line")
username=$(sed -n 's/.*create-admin \([^ ]*\).*/\1/p' <<<"$admin_line")
[[ -n "$password" && -n "$username" ]] || { echo "Couldn't read the admin name/password from: $admin_line" >&2; exit 1; }

work=$(mktemp -d)
cp -r "$root/deploy" "$work/deploy"
cleanup() {
  if [[ "${QUICKSTART_KEEP:-0}" == 1 ]]; then echo "QUICKSTART_KEEP=1: left running in $work/deploy"; return; fi
  (cd "$work/deploy" && docker compose down -v --remove-orphans >/dev/null 2>&1) || true
  sudo rm -rf "$work" 2>/dev/null || rm -rf "$work"
}
trap cleanup EXIT

script="$work/quickstart.sh"
{
  echo "set -euo pipefail"
  echo "export MARCHES_VERSION=$version MARCHES_DOMAIN=localhost PROXY=port MARCHES_PORT=$port"
  printf '%s\n' "$block" | sed "0,/^export MARCHES_VERSION=.*/{//d}"
} > "$script"
echo "==> Running the quick start (version $version) in $work/deploy"
(cd "$work/deploy" && bash "$script") || {
  (cd "$work/deploy" && docker compose ps -a && docker compose logs --tail 80) || true
  exit 1
}

echo "==> Signing in as $username"
body=$(jq -nc --arg u "$username" --arg p "$password" '{username:$u,password:$p}')
for _ in $(seq 30); do
  # Double-submit CSRF, as the browser does: the same random value as cookie and header.
  code=$(curl -s -o "$work/login.json" -w '%{http_code}' -H 'Content-Type: application/json' \
    -b "marches_csrf=quickstart-check" -H "X-CSRF-Token: quickstart-check" -d "$body" "http://127.0.0.1:$port/api/auth/login" || true)
  [[ "$code" == 502 || "$code" == 000 ]] || break
  sleep 2
done
cat "$work/login.json"; echo
[[ "$code" == 200 ]] || { echo "Sign-in returned HTTP $code" >&2; exit 1; }
jq -e --arg u "$username" '.username == $u and .is_superuser == true' "$work/login.json" >/dev/null \
  || { echo "Signed in, but not as a site admin named $username" >&2; exit 1; }

unhealthy=$(cd "$work/deploy" && docker compose ps --format '{{.Service}} {{.Health}}' | grep -v ' healthy$' | grep -v ' $' || true)
[[ -z "$unhealthy" ]] || { echo "Not healthy: $unhealthy" >&2; exit 1; }
echo "==> Quick start works: $username is a site admin."
