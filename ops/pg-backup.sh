#!/usr/bin/env bash
# Reads libpq connection settings and an already verified GnuPG recipient.
# No secret in arguments. Never write plaintext to the filesystem.
set -euo pipefail
umask 077
if [[ $# != 2 || ! $1 =~ ^[a-fA-F0-9]{40}([a-fA-F0-9]{24})?$ || ! -d $2 ]]; then
  echo 'Gunakan pg-backup.sh FINGERPRINT_PENERIMA DIREKTORI_PRIVAT' >&2
  exit 2
fi
: "${PGHOST:?Tetapkan PGHOST secara eksplisit}"
: "${PGDATABASE:?Tetapkan PGDATABASE secara eksplisit}"
: "${PGUSER:?Tetapkan PGUSER secara eksplisit}"
case "$PGHOST" in
  /*) ;;
  *) [[ ${PGSSLMODE:-} == verify-full ]] || {
    echo 'Gunakan TLS verify-full untuk jaringan atau jalankan dari soket PostgreSQL lokal tepercaya.' >&2
    exit 2
  };;
esac
export PGCONNECT_TIMEOUT=10
export PGOPTIONS='-c default_transaction_read_only=on'
dir=$(cd -- "$2" && pwd -P)
gpg --batch --list-keys "$1" >/dev/null
valid=$(psql -XwAt -v ON_ERROR_STOP=1 -c "SELECT to_regclass('public.users') IS NOT NULL AND to_regclass('public.messages') IS NOT NULL AND to_regclass('public.attachments') IS NOT NULL")
[[ $valid == t ]] || { echo 'Skema PPA tidak ditemukan.' >&2; exit 1; }
out=$(mktemp "$dir/ppa-$(date -u +%Y%m%dT%H%M%SZ)-XXXXXXXX")
trap 'unlink "$out" 2>/dev/null || true' EXIT
pg_dump --no-password --format=custom --lock-wait-timeout=10s |
  gpg --batch --no-auto-key-retrieve --compress-algo none --recipient "$1" --encrypt > "$out"
[[ -s $out ]]
# Hard link avoids overwriting an existing archive, including on name collision.
ln -- "$out" "$out.dump.gpg"
sha256sum -- "$out.dump.gpg"
