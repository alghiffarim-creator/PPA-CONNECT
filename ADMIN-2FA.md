# Verifikasi dua faktor untuk admin PPA CONNECT

Pembaruan ini berlaku untuk peran `admin` dan `department_admin`. Staf tetap bisa memilih 2FA. Uji pada salinan terisolasi terlebih dahulu. Gunakan frontend dan backend versi yang sama. Hentikan proses backend lama sebelum menjalankan versi baru agar proses lama tidak menerbitkan sesi tanpa verifikasi.

## Sebelum mengaktifkan

1. Pastikan hanya pemilik sah yang mengetahui sandi setiap admin. Pendaftaran perangkat pertama mengandalkan sandi tersebut. Jika masih ada sandi awal yang diketahui bersama, selesaikan penggantian sandi melalui jalur tepercaya lebih dahulu.
2. Pastikan HTTPS berfungsi dan jam server serta ponsel sinkron. Pertahankan SECRET_KEY yang sama dan simpan cadangannya secara aman. Perubahan kunci dapat menyebabkan faktor lama tidak terbaca.
3. Periksa bahwa tujuan database, penyimpanan, dan notifikasi khusus uji. Siapkan cadangan yang sudah diuji pemulihannya.
4. Saat pertama dijalankan, migrasi mencabut sesi semua admin. Sesi staf biasa tetap berlaku. Admin yang sudah mengaktifkan 2FA dapat memakai perangkatnya yang sekarang.

## Masuk melalui web

1. Masukkan email dan sandi. Di Google Authenticator, tekan + lalu pilih Pindai kode QR. Jika menggunakan satu HP, buka opsi kunci manual dan pilih jenis berbasis waktu. Selesaikan dalam 10 menit. Jangan membagikan atau memotret QR maupun kunci.
2. Masukkan kode enam digit. Simpan delapan kode pemulihan di tempat aman terpisah dari perangkat utama. Kode ini hanya ditampilkan sekali.
3. Masuk kembali dengan sandi dan kode Authenticator berikutnya. Kode pendaftaran tidak dapat digunakan ulang.
4. Jika perangkat hilang, masukkan satu kode pemulihan di kolom kode saat masuk. Daftarkan perangkat pengganti. Faktor lama, sesi lama, langganan push lama, dan semua kode pemulihan lama dicabut ketika verifikasi perangkat baru berhasil. Sampai verifikasi selesai faktor lama masih berlaku. Jika perangkat dicuri, segera cabut sesi terdampak melalui admin lain.

Pendaftaran dan penggantian perangkat dilakukan melalui web. Klien lain perlu mendukung respons HTTP 428 untuk tantangan dan 202 untuk kode pemulihan. Keduanya tidak menerbitkan sesi. Jangan mencatat isi respons login.

## Verifikasi lokal

Dari backend dengan dependensi requirements.txt dan httpx, jalankan `python -m unittest discover -s tests`. Dari frontend jalankan `npm ci` lalu `npm run build`. Uji juga di PostgreSQL terpisah sebelum demonstrasi Railway. Pastikan sesi lama ditolak dan sandi saja tidak membuka chat atau API admin. Jangan memasukkan rahasia atau tangkapan layar kode ke laporan pengujian.
