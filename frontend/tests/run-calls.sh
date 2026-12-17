#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
npm run build
temp="$(mktemp -d)"
export PPA_TEST_DIST="$temp/static"
export PPA_TEST_TLS="$temp/tls"
mkdir "$PPA_TEST_DIST"
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj /CN=localhost \
  -keyout "$PPA_TEST_TLS.key" -out "$PPA_TEST_TLS.crt" 2>/dev/null
"${PYTHON:-python3}" ../backend/tests/sealed_server.py &
server=$!
trap 'kill "$server" 2>/dev/null || true; rm -f "$PPA_TEST_TLS.key" "$PPA_TEST_TLS.crt"; rmdir "$PPA_TEST_DIST" "$temp"' EXIT
for i in {1..80}; do
  kill -0 "$server"
  if curl -kfsS https://127.0.0.1:3813/api/health >/dev/null 2>&1; then break; fi
  sleep .25
done
node tests/calls.cjs
