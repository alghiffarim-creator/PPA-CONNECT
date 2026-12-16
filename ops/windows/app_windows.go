package main

import (
	"context"
	"crypto/sha256"
	_ "embed"
	"errors"
	"filippo.io/age"
	"fmt"
	"golang.org/x/sys/windows"
	"html"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"syscall"
	"time"
	"unsafe"
)

//go:embed railway.exe
var railway []byte
var root, bin, folder, task, exe string
var target = []string{"ssh", "-p", "ea005477-0c71-4dd8-b97c-6308c875ad37", "-e", "e1189dd1-b36a-4321-b771-f773bee163e2", "-s", "b815a180-4e7f-4e43-b60a-a6b4b14b8fca", "--"}
var keyError = errors.New("Kunci lokal tidak bisa dibuka. Gunakan akun Windows asli dan simpan kunci lama.")

func ptr(s string) *uint16 { p, _ := windows.UTF16PtrFromString(s); return p }
func dpapi(b []byte, seal bool) ([]byte, error) {
	if len(b) == 0 {
		return nil, keyError
	}
	in := windows.DataBlob{Size: uint32(len(b)), Data: &b[0]}
	var out windows.DataBlob
	var e error
	if seal {
		e = windows.CryptProtectData(&in, nil, nil, 0, nil, 1, &out)
	} else {
		e = windows.CryptUnprotectData(&in, nil, nil, 0, nil, 1, &out)
	}
	if e != nil {
		return nil, keyError
	}
	defer windows.LocalFree(windows.Handle(unsafe.Pointer(out.Data)))
	return append([]byte{}, unsafe.Slice(out.Data, out.Size)...), nil
}
func exclusive(p string, b []byte) error {
	f, e := os.OpenFile(p, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0600)
	if e != nil {
		return e
	}
	_, e = f.Write(b)
	if e == nil {
		e = f.Sync()
	}
	e2 := f.Close()
	if e != nil {
		return e
	}
	return e2
}
func identity(create bool) (*age.X25519Identity, error) {
	path := filepath.Join(root, "key.dpapi")
	b, e := os.ReadFile(path)
	if os.IsNotExist(e) && create {
		existing, _ := filepath.Glob(filepath.Join(folder, "*.age"))
		if len(existing) > 0 {
			return nil, keyError
		}
		k, e := age.GenerateX25519Identity()
		if e != nil {
			return nil, e
		}
		sealed, e := dpapi([]byte(k.String()), true)
		if e != nil {
			return nil, e
		}
		if e = exclusive(path, sealed); e != nil {
			return nil, e
		}
		return identity(false)
	}
	if e != nil {
		return nil, keyError
	}
	raw, e := dpapi(b, false)
	if e != nil {
		return nil, e
	}
	k, e := age.ParseX25519Identity(string(raw))
	if e != nil {
		return nil, keyError
	}
	return k, nil
}
func materialize(path string, b []byte) error {
	if old, e := os.ReadFile(path); e == nil {
		if sha256.Sum256(old) != sha256.Sum256(b) {
			return errors.New("Berkas aplikasi berbeda. Periksa instalasi.")
		}
		return nil
	} else if !os.IsNotExist(e) {
		return e
	}
	return exclusive(path, b)
}
func setup() error {
	base := os.Getenv("LOCALAPPDATA")
	if !filepath.IsAbs(base) {
		return errors.New("LOCALAPPDATA tidak tersedia.")
	}
	root = filepath.Join(base, "PPA Backup")
	folder = filepath.Join(root, "Arsip")
	bin = filepath.Join(root, "railway-5.89.3.exe")
	exe = filepath.Join(root, "PPA Backup 1.0.exe")
	u, e := windows.GetCurrentProcessToken().GetTokenUser()
	if e != nil {
		return e
	}
	task = "PPA-Backup-" + u.User.Sid.String()
	if e = os.MkdirAll(folder, 0700); e != nil {
		return e
	}
	if e = materialize(bin, railway); e != nil {
		return e
	}
	sys := filepath.Join(os.Getenv("SystemRoot"), "System32")
	os.Setenv("PATH", filepath.Join(sys, "OpenSSH")+";"+sys+";"+os.Getenv("PATH"))
	os.Setenv("RAILWAY_NO_TELEMETRY", "1")
	os.Unsetenv("RAILWAY_TOKEN")
	os.Unsetenv("RAILWAY_API_TOKEN")
	return nil
}
func interactive(args ...string) error {
	var si windows.StartupInfo
	si.Cb = uint32(unsafe.Sizeof(si))
	var pi windows.ProcessInformation
	line := windows.ComposeCommandLine(append([]string{bin}, args...))
	e := windows.CreateProcess(ptr(bin), ptr(line), nil, nil, false, windows.CREATE_NEW_CONSOLE, nil, ptr(root), &si, &pi)
	if e != nil {
		return e
	}
	defer windows.CloseHandle(pi.Process)
	defer windows.CloseHandle(pi.Thread)
	_, e = windows.WaitForSingleObject(pi.Process, windows.INFINITE)
	if e != nil {
		return e
	}
	var code uint32
	if windows.GetExitCodeProcess(pi.Process, &code) != nil || code != 0 {
		return errors.New("Login atau SSH belum berhasil. Periksa izin Railway dan OpenSSH Client.")
	}
	return nil
}
func command(ctx context.Context, file string, args ...string) *exec.Cmd {
	c := exec.CommandContext(ctx, file, args...)
	c.Dir = root
	c.SysProcAttr = &syscall.SysProcAttr{HideWindow: true, CreationFlags: windows.CREATE_NO_WINDOW}
	return c
}
func record(s string) {
	f, e := os.OpenFile(filepath.Join(root, "riwayat.txt"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0600)
	if e == nil {
		defer f.Close()
		fmt.Fprintln(f, time.Now().In(wita).Format("02 Jan 2006 15:04 WITA"), "  ", s)
	}
}
func backup() (string, error) {
	h, e := windows.CreateFile(ptr(filepath.Join(root, "busy.lock")), windows.GENERIC_WRITE, 0, nil, windows.OPEN_ALWAYS, windows.FILE_ATTRIBUTE_NORMAL, 0)
	if e != nil {
		return "", errors.New("Backup lain berjalan atau folder terkunci.")
	}
	defer windows.CloseHandle(h)
	key, e := identity(false)
	if e != nil {
		return "", e
	}
	ctx, cancel := context.WithTimeout(context.Background(), 45*time.Minute)
	defer cancel()
	c := command(ctx, bin, append(target, "sh", "-s")...)
	c.Stdin = strings.NewReader(dumpScript)
	out, e := c.StdoutPipe()
	if e != nil {
		return "", e
	}
	if e = c.Start(); e != nil {
		return "", e
	}
	// Close the pipe as well if an SSH subprocess survives the CLI timeout.
	stop := context.AfterFunc(ctx, func() { out.Close() })
	defer stop()
	waited := false
	path, e := archive(out, func() error { waited = true; return c.Wait() }, folder, key)
	if !waited {
		out.Close()
		cancel()
		c.Wait()
	}
	if e != nil {
		return "", e
	}
	st, e := os.Stat(path)
	if e != nil {
		return "", e
	}
	return fmt.Sprintf("%s  •  %.2f MiB", filepath.Base(path), float64(st.Size())/1048576), nil
}
func runBackup() (string, error) {
	s, e := backup()
	if e != nil {
		record("GAGAL   Periksa akses SSH, login, kunci dan ruang disk.")
		return "", e
	}
	record("TERVERIFIKASI   " + s)
	return s, nil
}
func schedule(action string) error {
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Second)
	defer cancel()
	ctl := filepath.Join(os.Getenv("SystemRoot"), "System32", "schtasks.exe")
	if action == "query" {
		return command(ctx, ctl, "/Query", "/TN", task).Run()
	}
	if action == "stop" {
		return command(ctx, ctl, "/Delete", "/TN", task, "/F").Run()
	}
	self, e := os.Executable()
	if e != nil {
		return e
	}
	b, e := os.ReadFile(self)
	if e != nil {
		return e
	}
	if e = materialize(exe, b); e != nil {
		return e
	}
	// 23:00 WITA = 15:00 UTC. A UTC boundary keeps the trigger independent of laptop time zone.
	date := time.Now().UTC()
	if date.Hour() >= 15 {
		date = date.AddDate(0, 0, 1)
	}
	xml := `<?xml version="1.0" encoding="UTF-8"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
<Triggers><CalendarTrigger><StartBoundary>` + date.Format("2006-01-02") + `T15:00:00Z</StartBoundary><Enabled>true</Enabled><ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay></CalendarTrigger></Triggers>
<Principals><Principal id="User"><UserId>` + strings.TrimPrefix(task, "PPA-Backup-") + `</UserId><LogonType>InteractiveToken</LogonType><RunLevel>LeastPrivilege</RunLevel></Principal></Principals>
<Settings><MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy><DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries><StopIfGoingOnBatteries>false</StopIfGoingOnBatteries><StartWhenAvailable>true</StartWhenAvailable><RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable><ExecutionTimeLimit>PT1H</ExecutionTimeLimit><RestartOnFailure><Interval>PT15M</Interval><Count>2</Count></RestartOnFailure></Settings>
<Actions Context="User"><Exec><Command>` + html.EscapeString(exe) + `</Command><Arguments>--daily</Arguments></Exec></Actions></Task>`
	f, e := os.CreateTemp(root, "jadwal-*.xml")
	if e != nil {
		return e
	}
	defer os.Remove(f.Name())
	_, e = io.WriteString(f, xml)
	f.Close()
	if e != nil {
		return e
	}
	return command(ctx, ctl, "/Create", "/TN", task, "/XML", f.Name(), "/F").Run()
}
