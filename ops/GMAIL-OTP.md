# PPA CONNECT · OTP melalui Gmail API

Gunakan Gmail khusus yang dikendalikan perusahaan dengan persetujuan tim IT. Penerima hanya perlu alamat email aktif yang benar di akun PPA CONNECT. Setiap kode dikirim secara individual. Karyawan tidak perlu menjadi pengguna penguji Google atau memberikan akses ke inbox.

## 1. Siapkan akun pengirim

- Buat akun di https://accounts.google.com/signup dan pilih alamat Gmail yang tersedia. Tidak perlu membeli domain. Hindari akun pribadi untuk operasional.
- Buka https://myaccount.google.com/security dan aktifkan Verifikasi 2 Langkah. Simpan kode pemulihan di tempat yang disetujui IT. Batasi akses akun karena salinan kode dapat muncul di folder Terkirim. Periksa penerusan otomatis, akses delegasi dan perangkat yang terhubung.
- Gmail konsumen membatasi pengiriman dan dapat menahan kiriman yang dianggap tidak biasa. Cek https://support.google.com/mail/answer/22839 sebelum peluncuran. Aplikasi juga membatasi lima pengiriman per akun per jam dan 60 per proses per jam. Jangan memakai satu inbox bersama untuk beberapa akun karyawan.

## 2. Google Cloud

1. Masuk dengan akun khusus di https://console.cloud.google.com/ dan buat proyek PPA CONNECT OTP.
2. Buka https://console.cloud.google.com/apis/library/gmail.googleapis.com di proyek tersebut. Klik Enable.
3. Di Google Auth Platform → Branding → Get started, isi nama aplikasi PPA CONNECT OTP, email dukungan dan kontak pengembang. Gunakan Audience → External untuk Gmail biasa. Pada tahap Testing, tambahkan hanya alamat Gmail pengirim ke Test users.
4. Di Data Access → Add or remove scopes, pilih hanya https://www.googleapis.com/auth/gmail.send lalu simpan. Izin ini dapat mengirim pesan atas nama akun. Jangan berikan akses baca atau hapus.
5. Buka Clients → Create client → Desktop app. Unduh JSON OAuth dari Google. Simpan di folder privat di luar proyek, folder sinkronisasi dan Git. Tidak perlu redirect URI Railway. Jangan pakai kunci service account.

## 3. Hubungkan akun sekali dari komputer tepercaya

Di Windows, instal Python 3.12 beserta Tcl/Tk dan Python Launcher dari https://www.python.org/downloads/ jika belum ada. Ekstrak paket panduan, buka folder berisi gmail_setup.py, lalu buka PowerShell di folder itu.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install "google-auth-oauthlib>=1.2.2,<2"
.\.venv\Scripts\python.exe gmail_setup.py
```

Matikan riwayat clipboard dan sinkronisasi clipboard sementara. Pilih JSON Desktop, masukkan alamat pengirim, lalu pilih akun Gmail yang sama di browser. Periksa nama proyek dan izin kirim sebelum menyetujui. Jika Google memblokir persetujuan, periksa test user atau verifikasi aplikasi dengan tim IT. Kembali ke jendela alat dalam lima menit. Alat memakai callback lokal 127.0.0.1 dan tidak menulis token ke file. Biarkan jendela terbuka sampai kelima nilai disimpan.

## 4. Aktifkan setelah kode Gmail dirilis

Versi produksi 3.0.9 awal hanya memahami Resend. Pastikan rilis yang menyertakan integrasi Gmail sudah terpasang sebelum menambahkan variabel. Di Railway pilih considerate-enjoyment → production → ppa-connect → Variables. Pastikan domain ppa-connect-production.up.railway.app. Salin nilai dengan tombol di alat bantu ke variabel dengan nama persis berikut.

| Nama | Isi |
|---|---|
| PPA_EMAIL_PROVIDER | gmail |
| PPA_EMAIL_FROM | Alamat Gmail khusus yang menyetujui akses |
| GMAIL_CLIENT_ID | ID OAuth Desktop |
| GMAIL_CLIENT_SECRET | Rahasia OAuth Desktop |
| GMAIL_REFRESH_TOKEN | Token penyegaran dari persetujuan Google |

Gunakan variabel layanan backend saja. Jangan pakai awalan VITE_, jangan tempelkan file JSON atau token ke chat, log atau repository. Simpan kredensial di pengelola rahasia perusahaan. Klik Selesai dan bersihkan riwayat clipboard. Terapkan perubahan Railway. Tidak perlu Resend, SMTP, password Gmail atau Railway Pro. Jika provider gmail gagal, aplikasi tidak beralih otomatis ke Resend.

## 5. Verifikasi dan operasi

- Periksa https://ppa-connect-production.up.railway.app/api/health setelah rilis. email_otp bernilai true hanya menandakan konfigurasi terisi. Pastikan pengirim benar dengan uji nyata.
- Pakai akun uji PPA dengan alamat penerima berbeda, password permanen dan tanpa Authenticator aktif. Isi email dan password di web, klik Kirim OTP ke email. Periksa kotak masuk serta spam. Masukkan enam digit dalam lima menit pada tab yang sama. Kode hanya berlaku sekali. Kirim ulang setelah satu menit membatalkan kode sebelumnya.
- Uji Passkey terpisah. Akun dengan Authenticator aktif tetap memakai Passkey atau Authenticator. Perubahan akun karyawan tetap memerlukan metode kuat. Pantau kapasitas bila banyak karyawan login pada awal shift.
- Untuk External + Testing dengan gmail.send, refresh token biasanya hanya berlaku tujuh hari. Sebelum dipakai rutin, tinjau Audience → Publish app bersama IT dan penuhi verifikasi Google bila diminta. gmail.send termasuk izin sensitif. Setelah status In production, jalankan alat lagi untuk token baru dan ganti nilai di Railway. Jangan mengandalkan token uji lama. Lihat https://developers.google.com/identity/protocols/oauth2#expiration dan https://developers.google.com/workspace/gmail/api/auth/scopes.
- Jika akses dicabut atau token habis, otorisasi ulang dan perbarui Railway. Jika ada dugaan kebocoran, cabut koneksi aplikasi di https://myaccount.google.com/connections, rotasi kredensial, dan hapus variabel yang terdampak. Untuk mematikan OTP, set PPA_EMAIL_PROVIDER ke disabled lalu terapkan perubahan. Portal tetap menyediakan Passkey.
