#!/usr/bin/env bash
# CI: start the real Caddyfile and API image locked down as in docker-compose.prod.yml
# and check what a visitor gets. Needs Docker; touches nothing outside its containers.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "FAIL: $1"; docker logs ct-web 2>&1 | tail -20; docker logs ct-api 2>&1 | tail -20; exit 1; }
cleanup() { docker rm -f ct-web ct-api >/dev/null 2>&1 || true; docker network rm ct-net >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup

# the compose file itself is valid
touch deploy/.env && trap 'cleanup; [ -s deploy/.env ] || rm -f deploy/.env' EXIT
SITE_ADDRESS=localhost docker compose -f deploy/docker-compose.prod.yml config -q

docker network create ct-net >/dev/null
docker build -q -t ct-api back-end >/dev/null
docker run -d --name ct-api --network ct-net --network-alias api \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true \
  -e ENV=prod -e SECRET_KEY="$(openssl rand -hex 32)" -e API_SECRET="$(openssl rand -hex 32)" \
  -e FRONTEND_ORIGIN=https://localhost -e BACKEND_PUBLIC_URL=https://localhost/api \
  -e COOKIE_SAMESITE=lax -e MONGO_URI="mongodb://nowhere.invalid/?serverSelectionTimeoutMS=500" ct-api >/dev/null
mkdir -p /tmp/ct-site && echo '<!doctype html><title>app</title>' > /tmp/ct-site/index.html
docker run -d --name ct-web --network ct-net -p 8443:443 \
  --read-only --cap-drop ALL --cap-add NET_BIND_SERVICE --security-opt no-new-privileges:true \
  -v ct-data:/data -v ct-config:/config -e SITE_ADDRESS=localhost \
  -v "$PWD/deploy/Caddyfile:/etc/caddy/Caddyfile:ro" -v /tmp/ct-site:/srv:ro caddy:2-alpine >/dev/null

get() { curl -ksS --max-time 10 --resolve localhost:8443:127.0.0.1 -D - "$@"; }
for i in $(seq 1 40); do
  if get https://localhost:8443/api/health 2>/dev/null | grep -q '"ok":true'; then break; fi
  [ "$i" = 40 ] && fail "the API never answered through Caddy"
  sleep 1
done

has() { grep -qiF -- "$2" <<<"$1" || fail "missing: $2"; }
once() { [ "$(grep -ci "^$2:" <<<"$1")" = 1 ] || fail "$2 should be sent exactly once"; }

page=$(get https://localhost:8443/pricing)
has "$page" "<title>app</title>"
for h in "content-security-policy: default-src 'self'; script-src 'self'; style-src 'self';" "x-frame-options: DENY" \
         "strict-transport-security: max-age=31536000; includeSubDomains" "x-content-type-options: nosniff" \
         "referrer-policy: strict-origin-when-cross-origin" "cross-origin-opener-policy: same-origin" "permissions-policy: "; do
  has "$page" "$h"
done
if grep -qi '^server:' <<<"$page"; then fail "the server header should be hidden"; fi

api=$(get https://localhost:8443/api/health)
for h in "content-security-policy: default-src 'none'" "cache-control: no-store" "referrer-policy: no-referrer"; do has "$api" "$h"; done
for h in strict-transport-security x-content-type-options referrer-policy; do once "$api" "$h"; done
get https://localhost:8443/api/openapi.json | grep -q "404" || fail "the API's route list should be hidden"

txt=$(get https://localhost:8443/.well-known/security.txt)
has "$txt" "Contact: https://localhost/contact?topic=security"
expires=$(date -d "$(grep '^Expires:' <<<"$txt" | cut -d' ' -f2 | tr -d '\r')" +%s)
[ "$expires" -gt "$(date +%s)" ] || fail "security.txt has expired: set a new Expires date in deploy/Caddyfile"
[ "$expires" -gt "$(( $(date +%s) + 30 * 86400 ))" ] || echo "::warning::security.txt expires within 30 days (deploy/Caddyfile)"
echo "hosting OK"
