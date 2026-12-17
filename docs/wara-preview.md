# Live Radar Mess Adaro Wara · Pratinjau v2.3

Simulasi tanpa GPS. PPA_WARA_DEMO_OWNER=1 membuka akses bagi pemilik radar yang masih berizin. Hapus variabel tersebut untuk mencabut akses pemilik. PPA_WARA_REFERENCE berisi lintang dan bujur referensi model dipisahkan koma untuk uji manual. Atur PPA_WARA_PREVIEW_ADMIN_IDS di backend dengan ID akun admin yang disetujui, pisahkan dengan koma, lalu jalankan ulang backend. Kosongkan variabel dan jalankan ulang untuk menonaktifkan akses. Muat ulang halaman untuk membuang tampilan yang sudah terbuka.

Buka Live Radar. Admin yang juga punya akses Tanjung dapat memilih Pratinjau Wara dari tampilan Tanjung. Admin khusus Wara langsung masuk simulasi. Server memeriksa peran dan ID saat denah diminta.

## Uji manual

1. Pilih contoh parkir, trotoar dan hunian. Ubah akurasi dan periksa status saat elips menyentuh pagar.
2. Geser simpul pagar dan periksa perubahan pusat. Coba silang dua sisi, batalkan perubahan, lalu pulihkan denah awal. Draf berada di memori dan hilang saat komponen ditutup.
3. Perbesar dan geser denah lalu kembali ke pusat. Ulangi di layar kecil.
4. Gunakan hanya hasil ukur independen di isian U1 dan U2. Biarkan kosong jika belum tersedia.

K1–K4 menghasilkan estimasi sementara dengan RMSE sekitar 10 m. Asumsi K3 dan K4 serta batas zona perlu diperiksa di lapangan. Simulasi tidak membaca GPS atau menampilkan petugas asli. Jangan gunakan untuk penilaian kehadiran.

## Pengujian otomatis

Dari backend jalankan `python -m unittest discover -s tests`. Dari frontend jalankan `node --test tests/wara.test.mjs` dan `npm run build`.
