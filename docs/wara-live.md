# Live Radar Mess Adaro Wara

PPA_WARA_LIVE=parking-v1 memilih site mess-wara. Pertahankan PPA_WARA_REFERENCE dari kalibrasi empat patokan dan hak admin radar yang sudah ada. Jadwal lama tetap di site terpisah. Gunakan satu worker karena sesi ada di memori.

Admin membuat shift Wara untuk petugas parkir. Saat shift aktif petugas memilih Mulai berbagi lokasi di Beranda dan menyetujui izin browser. Berbagi berakhir ketika meninggalkan Beranda, memasuki jeda, kehilangan izin atau menekan Hentikan berbagi. Muat ulang aplikasi setelah pembaruan.

HP dan server memeriksa perkiraan pagar, zona privat dan bagian parkir yang diizinkan. RMSE sekitar 10 m dipakai sebagai margin awal, bukan jaminan batas galat. GPS yang kurang teliti bisa ditolak di seluruh parkir. Uji dengan peserta di lokasi yang diketahui sebelum mengandalkan posisi. Jangan jadikan hasil sebagai bukti absensi atau pelanggaran.

Admin melihat pin setelah dua bacaan sah dengan selisih minimal 10 detik. Panel memuat ulang setiap 5 detik. Posisi terakhir kedaluwarsa paling lambat 45 detik sejak pembacaan. Tidak ada penyimpanan lintasan. Jika posisi luar muncul, hentikan uji dan pulihkan deployment simulasi sebelumnya beserta konfigurasi asal.
