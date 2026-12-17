package main

import (
	"bytes"
	"crypto/rand"
	"errors"
	"filippo.io/age"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestArchive(t *testing.T) {
	d := t.TempDir()
	k, _ := age.GenerateX25519Identity()
	wrong, _ := age.GenerateX25519Identity()
	raw := make([]byte, 200000)
	rand.Read(raw)
	copy(raw, "PGDMP")
	stream := append([]byte(marker+"\n"), raw...)
	stream = append(stream, []byte(finish)...)
	ok := func() error { return nil }
	for _, bad := range [][]byte{stream[:100], stream[:len(stream)-1], []byte("bad\n"), []byte(marker + "\nnot-a-dump" + finish)} {
		if _, e := archive(bytes.NewReader(bad), ok, d, k); e == nil {
			t.Fatal("truncation")
		}
	}
	if _, e := archive(bytes.NewReader(stream), func() error { return errors.New("exit 1") }, d, k); e == nil {
		t.Fatal("ssh exit")
	}
	if x, _ := os.ReadDir(d); len(x) != 0 {
		t.Fatal("partial")
	}
	f, e := archive(bytes.NewReader(stream), ok, d, k)
	if e != nil {
		t.Fatal(e)
	}
	if _, e = verify(f, wrong); e == nil {
		t.Fatal("wrong key")
	}
	data, _ := os.ReadFile(f)
	if bytes.Contains(data, raw[15:100]) {
		t.Fatal("plaintext")
	}
	data[len(data)-4] ^= 1
	os.WriteFile(f, data, 0600)
	if _, e = verify(f, k); e == nil {
		t.Fatal("tampering")
	}
}
func TestLocalPostgres(t *testing.T) {
	if os.Getenv("PPA_SYNTHETIC_LAB") != "1" {
		t.Skip()
	}
	k, _ := age.GenerateX25519Identity()
	d := t.TempDir()
	c := exec.Command("sh", "-s")
	script := strings.Replace(dumpScript, "export PGHOST=127.0.0.1 PGPORT=5432", "export", 1)
	c.Stdin = strings.NewReader(script)
	c.Stderr = os.Stderr
	pipe, _ := c.StdoutPipe()
	if e := c.Start(); e != nil {
		t.Fatal(e)
	}
	name, e := archive(pipe, c.Wait, d, k)
	if e != nil {
		t.Fatal(e)
	}
	f, _ := os.Open(name)
	defer f.Close()
	r, e := age.Decrypt(f, k)
	if e != nil {
		t.Fatal(e)
	}
	restore := exec.Command("pg_restore", "--no-owner", "--no-privileges", "--single-transaction", "-d", "ppa_win_restore")
	restore.Stdin = r
	restore.Stderr = os.Stderr
	if e = restore.Run(); e != nil {
		t.Fatal(e)
	}
	if _, e = io.Copy(io.Discard, r); e != nil {
		t.Fatal(e)
	}
	t.Log(filepath.Base(name))
}
