# Live Radar V10 untuk akun PPA Connect

Dashboard dan API menggunakan https://ppa-connect-production.up.railway.app dengan akun, OTP, jadwal dan izin admin yang sudah ada. Panduan USB dan akun dummy di dokumen staging hanya berlaku untuk pengujian terpisah.

## Android

1. Gunakan APK rilis **PPA Radar V10** dengan paket `id.ppa.radar.production`. Aplikasi dapat terpasang berdampingan dengan APK uji. Periksa label V10 · PROD dan nama domain production sebelum memasukkan akun. Jangan memasang CA uji untuk aplikasi ini.
2. Login menggunakan akun karyawan. Isi OTP bila diaktifkan. Pengguna perlu penugasan Wara dari admin selama shift aktif. Menggunakan akun yang sama di HP dan website menghasilkan sesi login terpisah.
3. Hentikan sesi berbagi dari browser terlebih dahulu. Satu penugasan hanya dapat memiliki satu pengirim aktif. Untuk berbagi saat layar terkunci, mulai dari aplikasi, setujui cakupan dan izinkan notifikasi serta lokasi presisi saat digunakan. Android tetap dapat menghentikan layanan.
4. Admin melihat dashboard Mess Wara V10 dari web. Pin muncul setelah dua bacaan aman. Kebijakan Wara aktif hanya mengecualikan musala. Jika di luar pagar, layanan berhenti. Jangan menggunakan status diam sebagai kesimpulan tentang kinerja.
5. Hentikan dari notifikasi atau aplikasi. Logout di browser tidak mengakhiri sesi Android. Mulai ulang secara manual setelah jeda shift, penghentian paksa atau restart server.

## Operasi

Website memakai konfigurasi Railway production yang sudah ada. Tidak ada perubahan skema atau impor data. Sesi radar berada di memori satu proses. Saat terjadi pergantian versi, periksa koneksi ulang dan mulai ulang berbagi dari HP bila diperlukan.

Untuk membangun ulang APK, gunakan JDK 21 dan SDK 35. Dari folder mobile jalankan perintah berikut.

```bash
npm ci
npx cap sync android
cd android
./gradlew :app:assembleRelease :app:testReleaseUnitTest -PradarOrigin=https://ppa-connect-production.up.railway.app
```

Tandatangani APK release menggunakan apksigner dan kunci rilis yang sama. Simpan keystore dan kata sandi di penyimpanan aman yang terpisah dari Git. Naikkan versionCode untuk pembaruan berikutnya.

Jika perlu rollback, pilih deployment V9 `f26497b8-eae0-4566-b823-f0beb10a9554` (commit `3d823fe`) di riwayat service ppa-connect pada Railway. Pertahankan konfigurasi production, hentikan sesi Android dan kembali ke berbagi web V9. Verifikasi health, login, pesan, panggilan dan akses radar. Jangan memulihkan atau mengganti database untuk rollback kode ini. Sebelum deployment berikutnya, selaraskan main dengan versi yang diinginkan.
