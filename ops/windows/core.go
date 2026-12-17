package main

import (
	"bufio"
	"bytes"
	"crypto/sha256"
	"errors"
	"filippo.io/age"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"time"
)

var wita = time.FixedZone("WITA", 8*3600)
var invalid = errors.New("Arsip tidak lengkap atau kunci tidak cocok.")

const marker = "PPA_DUMP_BEGIN_V1"
const finish = "PPA_DUMP_FINISHED_V1"

// No credentials leave the database container. The SSH client supplies stdin.
const dumpScript = `set -eu
export PGUSER="${POSTGRES_USER:-postgres}"
export PGDATABASE="${POSTGRES_DB:-$PGUSER}"
export PGPASSWORD="${POSTGRES_PASSWORD:-}"
export PGHOST=127.0.0.1 PGPORT=5432 PGCONNECT_TIMEOUT=12
export PGOPTIONS='-c default_transaction_read_only=on'
test "$(psql -XwAt -v ON_ERROR_STOP=1 -c "SELECT to_regclass('public.users') IS NOT NULL AND to_regclass('public.messages') IS NOT NULL AND to_regclass('public.attachments') IS NOT NULL")" = t
printf 'PPA_DUMP_BEGIN_V1\n'
pg_dump -w --format=custom --lock-wait-timeout=10s
printf 'PPA_DUMP_FINISHED_V1'
`

func verify(name string, key *age.X25519Identity) ([32]byte, error) {
	var zero [32]byte
	f, e := os.Open(name)
	if e != nil {
		return zero, e
	}
	defer f.Close()
	r, e := age.Decrypt(f, key)
	if e != nil {
		return zero, invalid
	}
	h := sha256.New()
	reader := io.TeeReader(r, h)
	var magic [5]byte
	if _, e = io.ReadFull(reader, magic[:]); e != nil || string(magic[:]) != "PGDMP" {
		return zero, invalid
	}
	if n, err := io.Copy(io.Discard, reader); err != nil || n < 128 {
		return zero, invalid
	}
	return [32]byte(h.Sum(nil)), nil
}

// Hold the final marker outside the encrypted stream. Publish only after SSH
// has exited successfully and the entire archive decrypts to identical bytes.
func archive(src io.Reader, wait func() error, dir string, key *age.X25519Identity) (string, error) {
	in := bufio.NewReader(src)
	for i := 0; ; i++ {
		b, e := in.ReadSlice('\n')
		if e != nil || i > 12 {
			return "", errors.New("Koneksi atau akses database gagal. Coba Hubungkan Railway lagi.")
		}
		if string(bytes.TrimSpace(b)) == marker {
			break
		}
	}
	if p, e := in.Peek(5); e != nil || string(p) != "PGDMP" {
		return "", invalid
	}
	f, e := os.CreateTemp(dir, ".ppa-*.partial")
	if e != nil {
		return "", e
	}
	tmp := f.Name()
	defer os.Remove(tmp)
	defer f.Close()
	enc, e := age.Encrypt(f, key.Recipient())
	if e != nil {
		return "", e
	}
	h := sha256.New()
	w := io.MultiWriter(enc, h)
	buf := make([]byte, 65536+len(finish))
	left := 0
	for {
		n, err := in.Read(buf[left:])
		left += n
		if extra := left - len(finish); extra > 0 {
			if _, e = w.Write(buf[:extra]); e != nil {
				return "", e
			}
			left = copy(buf, buf[extra:left])
		}
		if err == io.EOF {
			break
		}
		if err != nil {
			return "", err
		}
	}
	if wait() != nil || string(buf[:left]) != finish {
		return "", invalid
	}
	if e = enc.Close(); e != nil {
		return "", e
	}
	if e = f.Sync(); e != nil {
		return "", e
	}
	if e = f.Close(); e != nil {
		return "", e
	}
	check, e := verify(tmp, key)
	if e != nil || check != [32]byte(h.Sum(nil)) {
		return "", invalid
	}
	target := filepath.Join(dir, fmt.Sprintf("PPA-%s-%x.dump.age", time.Now().In(wita).Format("20060102-150405"), check[:6]))
	if _, e = os.Stat(target); !os.IsNotExist(e) {
		return "", errors.New("Tujuan sudah ada.")
	}
	if e = os.Rename(tmp, target); e != nil {
		return "", e
	}
	return target, nil
}
