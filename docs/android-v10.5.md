# PPA Radar Android V10.5 • Catatan rilis keamanan

Paket id.ppa.radar.production, versionCode 4, Android 8 atau lebih baru, 3.733.732 byte. Untuk memperbarui, hentikan sesi berbagi, masuk ke Beranda, ketuk **Unduh APK Android V10.5** dan buka file. Pilih Perbarui jika V10.4 production sudah terpasang. Biarkan Play Protect aktif. Jika Android menolak pembaruan karena sertifikat berbeda atau memberi peringatan keamanan, hentikan instalasi dan hubungi IT. Jangan menghapus versi lama untuk melewati peringatan.

## Identitas rilis

- SHA-256 APK `79f7eace2b08bc4189c7dcae3ea9fe8c25831080cd61c2f8073a1030367dcf25`
- SHA-256 sertifikat `18085891a733531a26278a825130e18386e022803a36d59ebc1184fd495c0904`
- Beranda menampilkan checksum melalui **Periksa SHA-256**. Di Windows jalankan `Get-FileHash .\PPA-Radar-V10.5-Android.apk -Algorithm SHA256`. Di Linux gunakan `sha256sum PPA-Radar-V10.5-Android.apk`. Jika nilainya berbeda, jangan instal. Android memverifikasi tanda tangan ketika memasang pembaruan.
- Website memerlukan login dan menolak unduhan jika file tidak cocok. Aplikasi memeriksa nama paket, domain, tanda tangan produksi dan mode debug sebelum login serta saat memulai layanan. Pemeriksaan lokal ini tidak menjamin deteksi semua modifikasi dan belum memakai Play Integrity.
- Token tetap di memori native, dibatasi ke rute yang diperlukan, dan salinan yang dikelola aplikasi dibersihkan setelah logout atau penolakan 401. Salinan sementara yang dibuat sistem dan pustaka jaringan tidak dapat dijamin hilang seketika. Jika logout dilakukan tanpa jaringan, pencabutan server mungkin belum terkonfirmasi. Perlindungan layar Android membatasi tangkapan layar dan pencerminan.

## Pemeriksaan

- ClamAV 1.5.5 dengan basis data daily 28218 dari image resmi clamav/clamav:latest-debian memindai APK dan isi hasil ekstraksinya. Ringkasan melaporkan 492 berkas dipindai, 0 terinfeksi, exit 0. Dua berkas JavaScript kosong dilewati. Pemindaian terpisah pada APK yang dikemas untuk Railway juga menghasilkan 0 terinfeksi.

- Sertifikat sama dengan V10.4. Verifikasi APK v2 dan v3 serta zipalign lulus. Tidak ada izin Android baru.
- Audit npm proyek mobile setelah memperbarui tar dan plist lewat overrides tidak melaporkan kerentanan. OSV tidak mengembalikan temuan untuk 56 koordinat paket Maven dari releaseRuntimeClasspath. Pemeriksaan ini hanya mencakup advisory yang tersedia untuk versi yang diperiksa.
- Delapan tes JVM, 30 tes backend, build release dan pemeriksaan lint vital lulus. Chromium menguji UI Android dengan plugin simulasi serta unduhan HTTPS lokal menggunakan akun staf tanpa shift pada lebar 360 dan 1280 piksel. Isi file unduhan cocok dengan APK bertanda tangan. Tes backend juga menguji kegagalan checksum, logout dan permintaan sebagian file.
- Jalankan `ops/check-android-release.sh` dari root untuk memverifikasi ulang file di repo dengan Android Build Tools dan ClamAV. Variabel CLAM_DB opsional menentukan direktori basis data. Skrip menolak basis data lebih lama dari tujuh hari.
- Pengujian pada HP fisik, emulator, Play Protect dan VirusTotal belum dilakukan. APK tidak diunggah ke pemindai publik. Pemindaian tidak menjamin ketiadaan malware. Uji pada perangkat percontohan sebelum instalasi massal.
- Rollback website melalui commit dd8d1ac. Android tidak otomatis turun versi. Jika V10.5 bermasalah, hentikan berbagi di aplikasi dan gunakan versi web sementara IT menyiapkan pembaruan dengan versionCode lebih tinggi. Tidak ada migrasi database.
