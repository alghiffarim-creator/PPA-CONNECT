# PPA Radar Android V10.4 • Panduan uji karyawan

APK ini terhubung langsung ke https://ppa-connect-production.up.railway.app/ dengan website V10.2. Hanya gunakan akun sendiri dan shift yang disetujui. Lokasi valid saat uji bisa dilihat admin Wara yang berwenang. Aplikasi khusus berbagi GPS ini memakai akun PPA Connect yang sudah ada. Dashboard, chat dan panggilan tetap ada di website.

## Instal tanpa USB

1. Gunakan Android 8 atau lebih baru dengan Google Play Services. Unduh PPA-Radar-V10.4-Android.apk langsung di HP, lalu buka dari Unduhan. Jika memakai V10.1 production, hentikan berbagi sebelum memperbarui. Paket dan sertifikat sama sehingga Android dapat menawarkan pembaruan.
2. Bila Android meminta izin memasang aplikasi dari sumber ini, izinkan sementara untuk aplikasi yang membuka APK dan matikan kembali setelah instalasi. Jika kebijakan kantor memblokir instalasi, hubungi pengelola HP. Jangan matikan Play Protect.
3. Buka PPA Radar V10. Periksa penanda V10.4 dan alamat production di bawah. Masuk dengan akun karyawan dan OTP jika diperlukan. Admin perlu menjadwalkan akun itu di Mess Wara hari ini. Tekan **Perbarui** untuk memeriksa shift.
4. Hentikan berbagi GPS web jika aktif. Satu penugasan hanya punya satu pengirim. Aktifkan Lokasi HP, centang **Lanjut otomatis pukul 13.00 WITA** jika disetujui dan ketuk **Setuju dan Mulai Berbagi Lokasi** saat aplikasi terbuka. Saat diminta, izinkan lokasi presisi selama menggunakan aplikasi dan notifikasi. Gunakan pintasan pengaturan jika pernah menolak.
5. Pastikan notifikasi Live Radar terlihat. Tunggu dua bacaan aman berjarak minimal 10 detik. Website boleh ditutup. Jangan mulai berbagi lagi dari website karena itu menggantikan sesi Android.

## Jadwal dan privasi

- Saat istirahat 12.00–13.00 WITA, GPS dijeda. Jika sudah disetujui, layanan mempertahankan notifikasi dan memeriksa sesi sebelum meminta GPS baru setelah istirahat. Android dapat menunda kelanjutan. Tanpa persetujuan, mulai ulang sendiri setelah istirahat.
- Berbagi berakhir saat shift selesai, paling lambat 16.50 WITA. Untuk berhenti lebih cepat, tekan **Hentikan Berbagi** pada notifikasi atau tombol berhenti dalam aplikasi. Keluar dari akun di aplikasi juga menghentikan layanan. Sesi web terpisah.
- HP menyaring lokasi di luar pagar, dekat musala dan batas yang tidak pasti. Area hunian, klinik dan area istirahat lain dalam pagar tetap dapat terlihat selama berbagi. Koordinat tidak diantrekan selama koneksi putus. Pin lama hilang setelah 45 detik. Posisi HP diam tidak membuktikan karyawan tidak bekerja.
- Target permintaan GPS 12 detik saat bergerak, 30 detik saat diam dan 35 detik saat baterai rendah atau mode hemat daya aktif. Saat koneksi gagal, aplikasi menjeda GPS dan mencoba kembali setelah 2, 4, 8, 16 lalu maksimal 32 detik. Waktu sebenarnya tergantung Android dan jaringan.
- Setelah Force Stop, restart sistem, restart layanan Railway, atau sesi kedaluwarsa, periksa login dan mulai kembali secara manual. Tidak ada mekanisme memaksa hidup kembali.

## Laporan pengujian

- Website V10.2 dipulihkan ke isi commit 78c3aa5. Railway SUCCESS, halaman dan health HTTP 200. Endpoint POST OwnTracks sudah tidak aktif. Tidak ada migrasi Neon.
- Simulasi lokal lulus untuk 29 tes backend termasuk 21 akun serentak, empat tes geometri frontend, pemulihan GPS web serta cincin warna profil.
- Build release Android dan lima tes JVM lulus, meliputi interval, batas istirahat dan akhir shift, percobaan ulang, validasi waktu posisi dan 421 kasus geometri. Kasus ini terdiri dari 414 titik grid sintetis dan tujuh tambahan, bukan pengujian ulang 414 titik lapangan asli.
- Simulasi Chromium lebar 360 piksel dengan pengganti plugin native lulus untuk login, jadwal, pintasan GPS, persetujuan, mulai, berhenti dan logout. Sertifikat APK cocok dengan V10.1 production. APK memakai paket id.ppa.radar.production, versionCode 3.
- Emulator dan perangkat fisik belum diuji. Belum ada angka pengukuran konsumsi baterai. Pengujian akun asli tidak dilakukan.

## Uji lapangan dan rollback

Gunakan dashboard admin yang berwenang untuk memeriksa waktu pembaruan selama layar terkunci 30 menit, menggunakan aplikasi lain 30 menit, browser ditutup, aplikasi diminimalkan dan dihapus dari recent apps. Ulangi dalam mode hemat daya. Uji jaringan terputus dan pulih, GPS mati dan aktif, izin dicabut serta Force Stop. Catat model HP, versi Android, jam mulai, jam selesai, persentase baterai awal dan akhir, serta durasi jeda GPS tanpa menyalin koordinat pribadi. Uji 21 perangkat fisik tetap diperlukan untuk memverifikasi perilaku nyata.

Jika ada masalah, hentikan layanan di notifikasi, keluar dari aplikasi dan gunakan GPS web V10.2 selama tab aktif. Untuk kembali ke APK V10.1, Android biasanya memerlukan pencopotan V10.4 sebelum memasang versi lebih lama. Pencopotan menghapus data lokal aplikasi. Tidak perlu memulihkan database atau mengganti website.
