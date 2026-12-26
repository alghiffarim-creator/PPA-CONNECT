# Login dengan OTP email

Untuk pengirim Gmail khusus tanpa domain, lihat [panduan Gmail API](GMAIL-OTP.md). Resend tetap menjadi pilihan bawaan bila PPA_EMAIL_PROVIDER belum diatur.

PPA CONNECT 3.0.9 menggunakan API HTTPS Resend. Tidak memerlukan SMTP atau Railway Pro.

1. Minta persetujuan IT untuk pengiriman email transaksi melalui Resend. Periksa alamat di akun karyawan, termasuk akun admin. Gunakan kotak masuk pribadi yang dikelola perusahaan, hindari alamat bersama atau yang dialihkan ke pihak luar.
2. Di Resend, verifikasi domain pengirim dan DNS sesuai instruksi penyedia. Buat API key dengan izin Sending access khusus domain pengirim. Alamat uji onboarding@resend.dev hanya untuk uji kirim ke alamat pemilik akun Resend.
3. Buka Railway → considerate-enjoyment → production → ppa-connect → Variables. Tambahkan RESEND_API_KEY dan PPA_EMAIL_FROM. Isikan alamat saja tanpa nama tampilan. Jangan unggah kunci ke GitHub atau chat. Terapkan perubahan dan tunggu layanan siap.
4. Pastikan /api/health menunjukkan email_otp bernilai true. Ini hanya memastikan konfigurasi tersedia. Uji pengiriman ke kotak masuk uji melalui login web dengan password permanen. Pilih Kirim OTP ke email. Periksa status Delivered di Resend, lalu masukkan kode enam digit di tab asal. Jangan bagikan kode atau tangkapan layar berisi kode.
5. Pastikan kode yang sudah dipakai, diganti atau berusia lima menit ditolak. Coba Passkey dan Radar dengan akun uji. Untuk menonaktifkan pengiriman, hapus kedua variabel, terapkan perubahan dan cabut kunci di Resend.

## Batasan

- Satu menit antar permintaan, lima pengiriman per akun per jam dan 60 per jam per proses. Batas paket penyedia tetap berlaku. Kode disimpan sebagai HMAC dengan maksimal lima percobaan. Batas login reguler tetap berlaku.
- Akun dengan Authenticator aktif tetap memakai Authenticator atau Passkey. Akun baru harus mengganti password sementara melalui alur biasa. Sesi email tidak dapat mengubah akun karyawan atau mengganti faktor yang sudah terdaftar.
- Email rentan phishing. Lindungi kotak masuk dengan MFA dan utamakan Passkey. Login aplikasi Radar tetap memakai mekanisme sebelumnya.
