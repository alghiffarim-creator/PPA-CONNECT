#!/bin/sh
set -eu
umask 077
test "$RAILWAY_SERVICE_NAME" = ppa-2fa-test
test "$RAILWAY_ENVIRONMENT_NAME" = staging
test "$PPA_MODE" = cloud
test "$PPA_STORAGE" = postgres
test -z "${DATABASE_URL:-}"
export PATH="/usr/lib/postgresql/15/bin:$PATH"
export PGHOST=/run/ppa-test
export PGDATA=/var/lib/postgresql/ppa-test
install -d -o postgres -g postgres -m 700 "$PGDATA"
install -d -o postgres -g ppa -m 750 "$PGHOST"
if [ ! -f "$PGDATA/PG_VERSION" ]; then
    gosu postgres initdb --encoding=UTF8 --locale=C --auth-local=peer --auth-host=reject >/dev/null
fi
gosu postgres pg_ctl -D "$PGDATA" -o "-k $PGHOST -c listen_addresses='' -c shared_buffers=16MB -c max_connections=30" -w start
if ! gosu postgres psql -Atc "SELECT 1 FROM pg_roles WHERE rolname='ppa'" | grep -qx 1; then
    gosu postgres createuser --no-superuser --no-createdb --no-createrole ppa
fi
if ! gosu postgres psql -Atc "SELECT 1 FROM pg_database WHERE datname='ppa_test'" | grep -qx 1; then
    gosu postgres createdb -O ppa ppa_test
fi
export DATABASE_URL='postgresql+psycopg://ppa@/ppa_test?host=/run/ppa-test'
export PPA_TANJUNG_RADAR_ADMIN_IDS=none PPA_WARA_RADAR_ADMIN_IDS=none PPA_WARA_PREVIEW_ADMIN_IDS=none
export PPA_WARA_LIVE=off PPA_WARA_DEMO_OWNER=0 PPA_CLAMSCAN=/disabled-in-2fa-test
exec gosu ppa python -m uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --workers 1 --no-proxy-headers --ws-max-size 16384 --no-server-header --no-access-log
