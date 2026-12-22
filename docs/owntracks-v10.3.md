# PPA Connect V10.3 • Uji pribadi iPhone

Hanya akun admin utama Wara yang juga punya akses Radar Wara bisa menghubungkan iPhone sendiri. Akun karyawan lain tetap memakai fitur sebelumnya. Uji ini mengandalkan penyaringan di server. Jangan sebarkan konfigurasi ke karyawan.

## Pemasangan awal

1. Pasang [OwnTracks](https://apps.apple.com/id/app/owntracks/id692424691) dari App Store. Gunakan instalasi khusus uji. Impor mengubah tujuan pengiriman aplikasi. Hindari mengimpor jika masih ada antrean lokasi lama atau konfigurasi lain yang dibutuhkan.
2. Masuk ke [PPA Connect](https://ppa-connect-production.up.railway.app/) di Safari dengan akun admin utama Wara. Di Radar Wara pastikan akun sendiri punya shift hari ini. Jika perlu tambahkan akun sendiri dengan jam dan tugas yang disetujui.
3. Saat shift aktif buka Beranda, cari **OwnTracks iPhone · Uji pribadi V10.3**. Gulir di dalam panel. Centang izin lanjut otomatis pukul 13.00 WITA bila diinginkan. Ketuk **Setuju & mulai OwnTracks**. Ini menggantikan sesi berbagi sebelumnya.
4. Ketuk **Unduh PPA-Radar.otrc**. Di File → Unduhan, pilih berkas → Bagikan → OwnTracks, lalu setujui impor. Jika diperlukan pilih Lainnya di menu Bagikan. File memuat kunci akses GPS pribadi. Hapus dari Unduhan dan Baru Dihapus setelah impor. Jangan unggah, kirim ke chat, atau masukkan password akun PPA ke OwnTracks.
5. Pastikan mode koneksi HTTP, URL HTTPS persis https://ppa-connect-production.up.railway.app/api/owntracks dan autentikasi aktif. Biarkan kredensial hasil impor. Jika unduhan hilang, cabut akses di Beranda lalu mulai ulang.
6. Di Pengaturan iPhone → Privasi & Keamanan → Layanan Lokasi → OwnTracks aktifkan **Selalu** dan **Lokasi Tepat**. Jika Selalu belum muncul, izinkan Saat Menggunakan terlebih dahulu, lalu periksa lagi. Aktifkan Segarkan App di Latar Belakang untuk OwnTracks dan izinkan data seluler.
7. Impor dimulai dalam mode Manual. Di OwnTracks pilih **Move** untuk mengaktifkan GPS. Jangan paksa tutup OwnTracks. Safari boleh ditinggalkan. Untuk uji awal matikan Mode Daya Rendah.

## Batas dan penghentian

- Setelah konfigurasi dan persetujuan, satu pilihan Move memulai pengiriman. Website tidak dapat mengubah mode iOS. Perlu mengaktifkan kembali izin bila pernah dimatikan. Setiap shift membutuhkan persetujuan baru. Login baru atau restart Railway bisa memerlukan impor ulang.
- OwnTracks bisa mengirim koordinat pribadi ke server termasuk di luar shift, di luar pagar dan dekat musala. Server menyaring sebelum menampilkan, tanpa membuat riwayat GPS. OwnTracks sendiri bisa menyimpan data lokal. Lokasi hunian dan klinik dalam pagar bisa tampil. Keluar pagar dengan posisi yang jelas mengakhiri sesi Radar.
- Server menjeda penerimaan saat 12.00–13.00 WITA dan menerima lagi hanya jika diizinkan serta shift masih berlaku. Pengiriman aplikasi dapat berlanjut. Agar tidak mengirim sama sekali selama jeda, matikan izin saat istirahat lalu aktifkan kembali dan pilih Move sesudahnya.
- Saat selesai pilih Quiet dan ubah izin lokasi OwnTracks ke Tidak Pernah. Tekan **Hentikan Radar & cabut akses** di Beranda untuk membatalkan kunci. Logout dan akhir shift juga memutus penerimaan Radar. Batas paling akhir 16.50 WITA.
- Uji di area aman dalam pagar. Tunggu dua bacaan valid berjarak minimal 10 detik. Periksa waktu GPS terakhir di Beranda atau pantau dari dashboard admin lain yang berwenang. Kunci layar 30 menit lalu ulangi saat menggunakan WhatsApp. Jangan simpulkan GPS selalu aktif hanya dari pin yang muncul saat membuka kembali aplikasi.
- iOS dapat membatasi frekuensi atau menunda GPS. Pin hilang setelah 45 detik tanpa data valid. Sampel lebih lama dari 10 detik dan sampel duplikat dibuang. Setelah jeda panjang diperlukan dua bacaan aman baru. Konfirmasi diam dilihat lewat Beranda PPA Connect.

## Verifikasi dan rollback

Simulasi HTTPS memakai SQLite sementara dan koordinat sintetis. Chromium menguji unduhan konfigurasi dan pencabutan akses dengan API simulasi. Pengujian iPhone fisik, konsumsi baterai, dan frekuensi GPS saat layar terkunci belum dilakukan.

Untuk membatalkan uji, matikan izin di perangkat dan cabut akses. Untuk rollback aplikasi, deploy ulang commit 78c3aa5 dari riwayat Railway atau revert commit V10.3 di main. Verifikasi /api/health dan tampilan V10.2. Tidak ada migrasi database. Restart menghapus sesi radar dan pasangan perangkat di memori.
