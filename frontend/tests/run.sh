#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")/.."
export PPA_TEST_DIST="$(mktemp -d)"
node --input-type=module -e "import {build} from 'vite';await build({configFile:false,base:'/test/',build:{outDir:process.env.PPA_TEST_DIST,rollupOptions:{input:'tests/probe.html'}}})"
"${PYTHON:-python3}" ../backend/tests/sealed_server.py &
server=$!
trap 'kill "$server" 2>/dev/null || true' EXIT
for i in {1..60}; do
  kill -0 "$server"
  if curl -fsS http://127.0.0.1:3812/api/health >/dev/null 2>&1; then break; fi
  sleep .25
done
node tests/sealed.cjs
