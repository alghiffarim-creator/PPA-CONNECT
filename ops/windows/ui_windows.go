package main

import (
	"fmt"
	"github.com/lxn/walk"
	. "github.com/lxn/walk/declarative"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
)

func main() {
	runtime.LockOSThread()
	e := setup()
	if len(os.Args) == 2 && os.Args[1] == "--daily" {
		if e == nil {
			_, e = runBackup()
		}
		if e != nil {
			os.Exit(1)
		}
		return
	}
	if e != nil {
		walk.MsgBox(nil, "PPA Backup", e.Error(), walk.MsgBoxIconError)
		return
	}
	var mw *walk.MainWindow
	var state, detail, clock *walk.TextLabel
	var rows *walk.TextEdit
	var controls *walk.Composite
	var auto *walk.PushButton
	blue := walk.RGB(15, 43, 72)
	muted := walk.RGB(74, 99, 120)
	bold := Font{Family: "Segoe UI", PointSize: 11, Bold: true}
	busy := false
	registered := false
	update := func() {
		registered = schedule("query") == nil
		if registered {
			clock.SetText("23.00 WITA   /   Jadwal terdaftar")
			auto.SetText("Matikan jadwal")
		} else {
			clock.SetText("Jadwal belum terdeteksi")
			auto.SetText("Aktifkan jadwal")
		}
		data, _ := os.ReadFile(filepath.Join(root, "riwayat.txt"))
		lines := strings.Split(strings.TrimSpace(string(data)), "\n")
		recent := ""
		for i := len(lines) - 1; i >= 0 && i >= len(lines)-5; i-- {
			recent += lines[i] + "\r\n"
		}
		if len(data) == 0 {
			recent = "Belum ada backup. Pilih Mulai otomatis untuk menghubungkan Railway."
		}
		rows.SetText(recent)
	}
	run := func(label string, fn func() (string, error)) {
		if busy {
			return
		}
		busy = true
		controls.SetEnabled(false)
		state.SetText(label)
		detail.SetText("Biarkan aplikasi terbuka sampai proses selesai.")
		go func() {
			s, e := fn()
			mw.Synchronize(func() {
				if e != nil {
					state.SetText("Perlu diperiksa")
					detail.SetText(e.Error())
				} else {
					state.SetText("Selesai")
					detail.SetText(s)
				}
				busy = false
				controls.SetEnabled(true)
				update()
			})
		}()
	}
	ask := func(msg string) bool {
		return walk.MsgBox(mw, "PPA CONNECT", msg, walk.MsgBoxYesNo|walk.MsgBoxIconQuestion) == walk.DlgCmdYes
	}
	backup := func() { run("Membuat backup terenkripsi…", runBackup) }
	connect := func() {
		if !ask("Masuk ke Railway dan izinkan SSH saat diminta. Setelah itu aplikasi akan membuat backup pertama dan memasang jadwal harian pukul 23.00 WITA untuk akun Windows ini. Lanjutkan?") {
			return
		}
		run("Ikuti petunjuk Railway di jendela terminal", func() (string, error) {
			if _, e := exec.LookPath("ssh.exe"); e != nil {
				return "", fmt.Errorf("Aktifkan OpenSSH Client di Optional Features Windows.")
			}
			if e := interactive("login"); e != nil {
				return "", e
			}
			if e := interactive(append(target, "pg_dump", "--version")...); e != nil {
				return "", e
			}
			if _, e := identity(true); e != nil {
				return "", e
			}
			if _, e := runBackup(); e != nil {
				return "", e
			}
			if e := schedule("start"); e != nil {
				return "", fmt.Errorf("Backup berhasil. Jadwal gagal dipasang. Periksa izin Task Scheduler.")
			}
			return "Backup terverifikasi. Ekspor kunci ke media terpisah sebelum menutup aplikasi.", nil
		})
	}
	toggle := func() {
		action := "start"
		if registered {
			action = "stop"
			if !ask("Hentikan jadwal harian? Semua arsip akan tetap tersimpan.") {
				return
			}
		}
		run("Mengatur jadwal…", func() (string, error) {
			if action == "start" {
				if _, e := identity(false); e != nil {
					return "", e
				}
			}
			if e := schedule(action); e != nil {
				return "", fmt.Errorf("Periksa izin Windows Task Scheduler.")
			}
			return "Pengaturan jadwal diperbarui.", nil
		})
	}
	export := func() {
		if !ask("File kunci dapat membuka semua backup. Simpan di USB terenkripsi atau tempat aman yang terpisah. Jangan unggah ke folder backup. Lanjutkan?") {
			return
		}
		dlg := walk.FileDialog{Title: "Simpan kunci pemulihan di tempat terpisah", FilePath: "PPA-Recovery-Key.txt", Filter: "Kunci age (*.txt)|*.txt"}
		if ok, e := dlg.ShowSave(mw); e != nil || !ok {
			return
		}
		run("Mengekspor kunci…", func() (string, error) {
			k, e := identity(false)
			if e != nil {
				return "", e
			}
			if strings.HasPrefix(strings.ToLower(filepath.Clean(dlg.FilePath)), strings.ToLower(root+"\\")) {
				return "", fmt.Errorf("Pilih lokasi di luar folder PPA Backup.")
			}
			if e = exclusive(dlg.FilePath, []byte(k.String()+"\n")); e != nil {
				return "", fmt.Errorf("Gunakan nama file baru dan folder yang dapat ditulis.")
			}
			return "Kunci tersimpan. Lindungi kunci ini seperti password utama.", nil
		})
	}
	verifyFile := func() {
		dlg := walk.FileDialog{Title: "Pilih arsip PPA", InitialDirPath: folder, Filter: "Arsip age (*.age)|*.age"}
		if ok, e := dlg.ShowOpen(mw); e != nil || !ok {
			return
		}
		run("Memeriksa arsip…", func() (string, error) {
			k, e := identity(false)
			if e != nil {
				return "", e
			}
			sum, e := verify(dlg.FilePath, k)
			if e != nil {
				return "", e
			}
			return fmt.Sprintf("Integritas enkripsi valid. SHA-256  %x", sum), nil
		})
	}
	button := func(t string, f func()) PushButton {
		return PushButton{Text: t, MinSize: Size{Width: 160, Height: 36}, OnClicked: f}
	}
	autoButton := button("Aktifkan jadwal", toggle)
	autoButton.AssignTo = &auto
	ui := MainWindow{AssignTo: &mw, Title: "PPA CONNECT   •   Backup Manager", MinSize: Size{Width: 720, Height: 542},
		Font: Font{Family: "Segoe UI", PointSize: 10}, Background: SolidColorBrush{Color: walk.RGB(245, 248, 251)},
		Layout: VBox{MarginsZero: true, Spacing: 0}, Children: []Widget{
			Composite{Background: SolidColorBrush{Color: blue}, Layout: VBox{Margins: Margins{Left: 24, Top: 16, Right: 24, Bottom: 16}, Spacing: 5}, Children: []Widget{
				TextLabel{Text: "PPA CONNECT     /     POSTGRESQL     •     PRODUKSI", TextColor: walk.RGB(90, 224, 216), Font: Font{Family: "Segoe UI", PointSize: 9, Bold: true}},
				TextLabel{Text: "Backup Manager", TextColor: walk.RGB(255, 255, 255), Font: Font{Family: "Segoe UI", PointSize: 21, Bold: true}},
				TextLabel{AssignTo: &clock, TextColor: walk.RGB(198, 221, 240), Text: "Jadwal harian"},
			}},
			Composite{Layout: VBox{Margins: Margins{Left: 24, Top: 14, Right: 24, Bottom: 10}}, Children: []Widget{
				TextLabel{AssignTo: &state, Text: "Backup PostgreSQL ke laptop", Font: bold, TextColor: blue},
				TextLabel{AssignTo: &detail, MinSize: Size{Width: 520, Height: 44}, Text: "Gunakan Mulai otomatis saat pertama kali. Laptop harus menyala, terhubung ke internet dan akun Windows tetap masuk.", TextColor: muted},
				Composite{AssignTo: &controls, Layout: Grid{Columns: 3, MarginsZero: true, Spacing: 8}, Children: []Widget{
					button("Mulai otomatis", connect), button("Backup sekarang", backup), autoButton,
					button("Buka arsip", func() { exec.Command(filepath.Join(os.Getenv("SystemRoot"), "explorer.exe"), folder).Start() }), button("Periksa arsip", verifyFile), button("Ekspor kunci", export),
				}},
				TextLabel{Text: "Riwayat terbaru", TextColor: blue, Font: bold},
				TextEdit{AssignTo: &rows, ReadOnly: true, VScroll: true, MinSize: Size{Height: 110}, Font: Font{Family: "Consolas", PointSize: 9}},
				TextLabel{Text: "SSH privat     /     Enkripsi age     /     Tanpa penghapusan otomatis", TextColor: muted},
			}},
		}}
	if e := ui.Create(); e != nil {
		walk.MsgBox(nil, "PPA Backup", e.Error(), walk.MsgBoxIconError)
		return
	}
	mw.Closing().Attach(func(c *bool, _ walk.CloseReason) { *c = busy })
	update()
	mw.Run()
}
