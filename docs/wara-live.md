# Live Radar Mess Adaro Wara · Cakupan kompleks

Konfigurasi memakai PPA_WARA_LIVE=compound-v2 dan PPA_WARA_REFERENCE untuk titik acuan. Gunakan satu worker karena sesi ada di memori. Jadwal Wara terpisah dari Tanjung. Versi ini memerlukan pembaruan frontend dan backend bersama. Jangan menyalin referensi sintetis pengujian ke produksi.

Admin membuat shift Wara. Saat shift aktif petugas memilih Mulai berbagi lokasi di Beranda dan menyetujui izin browser. Berbagi berjalan di seluruh menu selama tab terlihat. Berbagi berakhir ketika tab disembunyikan atau ditutup, shift dijeda atau selesai, izin dicabut, posisi jelas di luar pagar, atau petugas menekan Hentikan berbagi.

HP dan server menguji seluruh poligon pagar. Parkir dan lapangan masuk cakupan. Hunian, fasilitas ibadah, klinik, area istirahat termasuk lapangan olahraga dan zona privat lain menutup detail. Admin tidak menerima koordinat saat akurasi melebihi 30 m atau lingkaran ketidakpastian menyentuh pagar atau zona privat. HP tetap mencoba saat GPS belum pasti. V8 memakai invers empat segitiga K1–K5 dalam koordinat utara/timur. Di luar segitiga GPS, pakai model global K1–K4. Denah SVG tetap. Kolam dikecualikan. Pada model lokal, periksa juga cakram konservatif pada denah dengan skala minimum 0,326 m/pt serta pertahankan pemeriksaan global. Pin dapat bergeser saat model berganti. V8.1 menggunakan margin filter 3 m untuk proyeksi lokal dan 11–16 m untuk proyeksi global. Pin hijau berarti posisi lolos pemeriksaan dan belum kedaluwarsa. Oranye berarti menunggu atau belum pasti, abu-abu berarti data tidak tersedia, merah berarti berbagi nonaktif. Margin dasar global 11 m berasal dari RMSE empat kontrol yang dibulatkan ke atas. Untuk setiap patokan, ambil selisih yang dibulatkan ke atas di radius 16 m, lalu kurangi 1 m setiap 10 m berikutnya. Pakai nilai tertinggi termasuk margin dasar. U1 (15,81 m) dan U2 (2,87 m) kini memengaruhi kebijakan margin dan perlu titik baru untuk menguji kebijakan ini secara independen.

Radius perkiraan memakai akar jumlah kuadrat akurasi HP dan margin setempat. Ini pendekatan uji dengan asumsi galat berbeda sumber. Independensi galat dan rentang pengaruh lokal belum divalidasi. Lingkaran saat memilih pin tidak menjamin posisi sebenarnya. Aturan ini lebih longgar daripada penjumlahan langsung dan dapat menambah salah tampil. Jangan gunakan untuk menyimpulkan ruangan atau kehadiran.

Sebelum V8, pada grid 0,5 m, perkiraan bagian luas pagar yang memenuhi aturan naik dari 2,76% ke 11,38% untuk GPS ±5 m dan dari 1,16% ke 7,30% untuk ±10 m. Persentase ini tidak mengukur keberhasilan perangkat nyata.

Setelah dua bacaan sah berselang minimal 10 detik, pin tampil. Satu bacaan meragukan menarik pin dengan sinyal tanpa koordinat dan mengulang konfirmasi. Panel memuat ulang setiap 5 detik. Posisi terakhir kedaluwarsa paling lambat 45 detik sejak pembacaan. Tidak ada penyimpanan lintasan.

Uji lapangan perlu memeriksa kembali gerbang, trotoar, lekukan pagar, zona privat, dan titik U1 serta U2. Jangan gunakan hasil uji sebagai bukti absensi atau pelanggaran.

U1 dan U2 memiliki selisih lokal 2,87 m dan 2,70 m. Ini bukan validasi margin 3 m untuk kompleks. Tidak ada akun contoh atau rute simulasi di radar produksi. Setelah pembaruan muat ulang halaman dan mulai kembali berbagi saat shift.
