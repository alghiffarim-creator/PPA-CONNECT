# PPA CONNECT V3.1 - Visual Motion Edition

Patch frontend untuk V3.0.2 Railway. Tidak mengubah backend, database, file media, kredensial, domain, atau Environment Variables. Tidak menambahkan pelacakan lokasi.

## Isi patch
- frontend/package.json: dependency GSAP 3.15.1, Motion 12.43.0, Lenis 1.3.30.
- frontend/src/animation.jsx: preferensi animasi, GSAP reveal dengan cleanup, Motion page fade, Lenis pada halaman konten desktop.
- frontend/src/animation.css: pengaturan, efek dashboard, dukungan tema dan reduced motion.
- frontend/src/main.jsx: integrasi halaman, animasi pesan terbaru, pengaturan.
- frontend/src/social.jsx: interaksi kartu Beranda.

Paket tidak mengandung package-lock.json baru. Lockfile harus dibuat ulang oleh npm di laptop; jangan push sebelum npm install dan npm run build berhasil. Dependency V3.0 lain tetap pada versi sebelumnya.

## Pemasangan Windows (PowerShell)
1. Pastikan file ZIP tersimpan di Downloads. Masuk ke folder proyek cloud yang terhubung GitHub (bukan proyek lokal V2.9).

```powershell
cd "$HOME\Downloads\PPA-CONNECT-V3.0-Cloud-Ready\PPA-CONNECT-V3.0"
git status --short
```

Jika ada perubahan source yang belum disimpan, amankan perubahan tersebut dahulu. Ekstrak ZIP langsung ke root proyek:

```powershell
Expand-Archive -LiteralPath "$HOME\Downloads\PPA-CONNECT-V3.1-Visual-Motion-Patch.zip" -DestinationPath . -Force
cd frontend
npm.cmd install --no-audit --no-fund
npm.cmd run build
```

Jalankan perintah satu per satu. Jika instalasi atau build gagal, jangan push dan jangan deploy; periksa error-nya. Tidak perlu menjalankan installer backend.

2. Setelah build berhasil, kembali ke root proyek, periksa dan commit hanya file perubahan:

```powershell
cd ..
git status --short
git add frontend/package.json frontend/package-lock.json frontend/src/main.jsx frontend/src/social.jsx frontend/src/animation.jsx frontend/src/animation.css
git commit -m "V3.1 Visual Motion Edition"
git push origin main
```

3. Railway: tunggu deployment otomatis jika aktif, atau pilih Deploy Latest Commit. Jangan mengganti Environment Variables. Setelah status Active, buka website dan refresh (Ctrl+F5). Pengaturan > Animasi tampilan dapat digunakan untuk mematikan animasi pada perangkat tersebut. Preferensi kurangi gerakan perangkat juga dihormati.

## Uji setelah deploy
- Buka halaman login, Beranda, lalu pindah antar menu; periksa transisi tanpa flicker.
- Arahkan kursor ke kartu Beranda dan klik; periksa navigasi.
- Scroll Beranda, Direktori, PPA News di desktop; pastikan scroll normal pada HP, chat, form dan modal.
- Kirim pesan antara dua akun; pastikan chat dan lampiran tetap berjalan.
- Uji tema terang, gelap dan PPA; matikan animasi dan aktifkan reduced motion OS.
- Periksa status deployment Railway dan penggunaan resource.

## Hasil verifikasi paket
10 file JSX lolos transpile TypeScript (syntax only). Layout fixture HTML/CSS Chromium lolos pada 320, 390 dan 1440 piksel di ketiga tema, dengan scroll native dan reduced motion. Registry npm tidak tersedia pada lingkungan pengujian, sehingga npm install, Vite build, animasi library sesungguhnya dan integrasi aplikasi belum bisa diuji. Build lokal adalah langkah wajib sebelum deployment. Tidak ada jaminan pengujian live sampai dijalankan pada perangkat pengguna.
