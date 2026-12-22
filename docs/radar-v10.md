# PPA Connect Live Radar V10 | Panduan uji
> Dokumen ini membahas staging. Untuk akun karyawan yang sudah ada, lihat [panduan production](radar-v10-production.md).

Branch `dev/live-radar-v10` berbasis V9 `3d823fe`. APK debug ini untuk uji lokal melalui USB. Staging jaringan memiliki konfigurasi tersendiri. Gunakan perangkat uji dan akun khusus. Baca [laporan verifikasi](radar-v10-tests.md) sebelum uji lapangan.

## Perubahan V9 ke V10

- Website React/Vite, FastAPI, Railway, autentikasi, OTP, sesi yang dapat dicabut dan skema Neon tetap dipakai. Aplikasi pendamping Capacitor 7 memuat antarmuka lokal untuk karyawan. Chat, voice note dan panggilan tetap di website. Sesi browser dan Android terpisah. Keluar di browser hanya mencabut sesi browser. Untuk mengakhiri pelacakan Android gunakan tombol aplikasi atau notifikasi, atau cabut sesi perangkat tersebut.
- Tombol mulai meminta persetujuan, izin presisi dan notifikasi. Kotlin memeriksa shift dan versi peta, lalu meminta GPS lewat Fused Location Provider dalam foreground service bertipe location. WebView hanya membaca status dan meneruskan aksi. Tidak ada restart otomatis, alarm pembangkit, izin lokasi sepanjang waktu, atau keharusan menyalakan layar. Android dan penghemat baterai pabrikan tetap dapat menghentikan layanan. Mulai kembali secara manual.
- Android memakai pagar, transformasi K1–K6, batas arah antarsegi dan margin V9. Filter Kotlin menguji setiap bacaan di HP. Server memvalidasi ulang. Hanya koordinat relatif utara/timur yang lolos beserta akurasi asli dan waktu yang dikirim. Browser mempertahankan penghalusan V9. Android mengirim bacaan langsung tanpa interpolasi. Akurasi ±10 m adalah sasaran, tidak dijamin.
- Kebijakan aktif V9 `wara-k6-musala` hanya mengecualikan bangunan musala. Lingkaran ketidakpastian yang menyentuhnya juga ditolak. Hunian, klinik, pelataran dan area istirahat bisa terlihat. Konfirmasikan cakupan ini dengan pemilik site sebelum uji lapangan. Daftar zona pratinjau lama berbeda. Pagar, parkir, lapangan, jalur, SVG, foto, animasi dan navigasi dipertahankan.
- Satu sesi per penugasan. Mulai di perangkat lain mengganti kunci lama. Shift, identitas, sesi login, urutan dan kunci diperiksa server. Batas waktu mengikuti WITA, jeda pukul 12.00–13.00 dan maksimum 16.50. Jeda memerlukan persetujuan mulai baru. Perubahan server saat HP offline diketahui setelah tersambung. Tenggat lokal tetap berlaku.
- Admin melihat 🟢 Live hingga ±5 m atau 🟡 Estimasi di atasnya bila lolos filter. Pin ditarik segera untuk sinyal tanpa posisi atau paling lambat 45 detik sejak sampel. 🟠 Koneksi terputus menandakan pembaruan kedaluwarsa. 🔴 Offline muncul untuk GPS tidak tersedia atau setelah 90 detik tanpa kabar. ⚫ Berbagi lokasi dihentikan muncul saat tidak ada sesi aktif dalam shift. Waktu terakhir memakai WITA. Saat berhenti tanpa koneksi, server hanya dapat mengenali keterlambatan.
- Satu worker menyimpan posisi dan episode diam di RAM sampai kedaluwarsa. Setelahnya metadata sesi dan waktu bisa tersisa sampai akhir jendela shift agar aplikasi dapat memulihkan sesi yang sama. Tidak ada antrean koordinat offline atau tabel riwayat baru. Pemulihan mengirim sinyal kosong, meminta GPS baru dan menunggu dua bacaan aman terpisah minimal 10 detik. Restart server memerlukan mulai ulang manual.
- Konfirmasi tersedia setelah 20 menit tanpa perpindahan terukur dengan akurasi yang memenuhi syarat. Sampel privat, tidak tersedia atau kasar memutus hitungan. Tugas stasioner menonaktifkannya. Diamnya HP tidak membuktikan karyawan berhenti bekerja.
- Untuk iOS, implementasikan plugin Capacitor bernama Radar dengan metode login, status, start, stop, reply dan logout dari `RadarPlugin.kt`. Ganti sumber GPS dengan Core Location, ikuti siklus izin iOS dan uji filter dengan fixture yang sama. Gunakan kontrak HTTPS `/api/field/me/radius` dan aksi start, inside, reply, stop. Belum ada aplikasi iOS.

## Menyiapkan staging USB

Gunakan komputer uji dengan Python 3.12, Node 22 atau 24, OpenSSL dan Android Platform Tools. Jalankan dari akar source pada Bash. Isikan acuan Wara yang disetujui dalam derajat desimal lintang,bujur. Hindari memakai data produksi atau acuan sintetis saat uji lapangan.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt httpx
(cd frontend && npm ci && npm run build)
read -rsp 'Kata sandi baru admin staging (minimal 14 karakter) ' ADMIN_PASSWORD
echo
read -rp 'Acuan Wara lintang,bujur ' PPA_WARA_REFERENCE
export ADMIN_PASSWORD PPA_WARA_REFERENCE
python mobile/staging.py
```

Server hanya mendengarkan loopback HTTPS pada port 8443. Folder privat `mobile/.staging` berisi SQLite uji, kunci sesi dan sertifikat lokal 14 hari. Admin pertama adalah `admin@ppa.local` dengan ID 1. Kata sandi awal hanya berlaku saat pembuatan. Jika sertifikat kedaluwarsa, hentikan server, pindahkan seluruh folder staging ke penyimpanan aman dan buat lingkungan uji baru.

1. Percayai hanya sertifikat publik `mobile/.staging/ca.crt` yang dibuat sendiri di profil browser uji. Buka https://localhost:8443. Buat akun karyawan uji dan jadwalkan shift Mess Wara saat ini. Pastikan waktu perangkat otomatis. Jangan menonaktifkan validasi TLS.
2. Gunakan HP uji Android 8 atau lebih baru dengan Google Play Services. Aktifkan USB debugging sementara, sambungkan kabel data, periksa identitas komputer sebelum menyetujui. Jalankan di terminal kedua dari akar source. Sesuaikan jalur APK bila diunduh ke folder lain.

```bash
adb devices
adb reverse tcp:8443 tcp:8443
adb push mobile/.staging/ca.crt /sdcard/Download/ppa-uji.crt
adb install -r PPA-Connect-V10-debug.apk
```

3. Di pengaturan keamanan Android pilih pemasangan sertifikat CA dari penyimpanan dan pilih ppa-uji.crt. Verifikasi sidik jari dengan `openssl x509 -in mobile/.staging/ca.crt -noout -fingerprint -sha256`. Hanya lakukan pada perangkat uji yang diizinkan karena CA pengguna dapat memengaruhi aplikasi lain. Kunci CA dihapus oleh skrip setelah penerbitan. APK debug menerima CA pengguna hanya untuk localhost. Jangan bagikan file kunci. Kabel dan server harus tetap tersambung.
4. Buka PPA Connect Radar, masuk dengan akun karyawan dan OTP jika aktif. Aktifkan lokasi perangkat, baca cakupan, centang persetujuan lalu pilih **Mulai Berbagi Lokasi**. Pilih **Saat aplikasi digunakan**, **Lokasi presisi** dan izinkan notifikasi. Jika dialog izin mengembalikan aplikasi dalam keadaan dijeda, ulangi mulai di layar aktif. Izin dapat diubah melalui Pengaturan → Aplikasi → PPA Connect Radar → Izin atau Notifikasi.
5. Periksa notifikasi **PPA Connect — Live Radar Aktif** dan status koneksi. Uji di dalam pagar di area yang disetujui. Jawab konfirmasi dengan membuka aplikasi. Pilih **Hentikan Berbagi** di notifikasi atau **Hentikan Berbagi Lokasi** di aplikasi. Periksa pin admin menghilang. Jika offline, tunggu TTL. Keluar dari akun.

## Build ulang dan staging jaringan

Gunakan JDK 21, Android SDK platform 35, build tools 34 dan 35 serta ANDROID_HOME. Dari akar source jalankan perintah berikut.

```bash
cd mobile
npm ci
npx cap sync android
cd android
./gradlew :app:assembleDebug :app:testDebugUnitTest
```

APK ada di `mobile/android/app/build/outputs/apk/debug/app-debug.apk`. Untuk uji tanpa kabel dan pengukuran baterai, siapkan host HTTPS staging khusus dengan sertifikat tepercaya dan backend V10 satu worker, database Neon uji terpisah, variabel cloud V9 serta `PPA_WARA_LIVE=compound-v2`, `PPA_WARA_REFERENCE` dan `PPA_WARA_RADAR_ADMIN_IDS` berisi ID admin site dipisah koma. Daftar kosong menolak semua. Bila variabel baru tidak ada, aturan admin V9 tetap berlaku. Gunakan `./gradlew :app:assembleDebug -PradarOrigin=https://nama-host-staging` dengan host sebenarnya. Jangan arahkan ke production. APK ini belum ditandatangani untuk distribusi.

## Rollback

1. Hentikan berbagi dan logout setiap perangkat uji. Jika perangkat hilang, cabut sesi login perangkat dari sistem akun. Periksa tidak ada pin setelah 45 detik. Untuk uji USB, putus penerusan dengan `adb reverse --remove tcp:8443`, hapus CA uji di HP dan browser, nonaktifkan USB debugging dan hentikan server.
2. Hapus APK uji melalui pengaturan atau `adb uninstall id.ppa.radar` bila data aplikasi uji boleh dihapus. Jangan menghapus data website.
3. Bila staging sudah memakai V10, kembalikan frontend dan backend bersama ke artefak V9 `3d823fe` serta konfigurasi akses lama. Restart satu worker untuk menghapus sesi radar sementara. Tidak perlu migrasi balik atau pemulihan database. Uji login, chat, voice note, panggilan, jadwal, musala dan berhenti berbagi. Prosedur ini hanya berlaku untuk staging.
