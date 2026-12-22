# Laporan verifikasi Live Radar V10

**Keputusan sementara — uji terbatas saja.** Belum ada bukti lapangan untuk penggunaan production. [Panduan instalasi, konfigurasi dan rollback](radar-v10.md).

## Hasil aktual di Cloud

| Lingkungan | Pemeriksaan | Hasil |
|---|---|---|
| Python 3.12, FastAPI, SQLite sementara | `cd backend && python -m unittest discover -s tests` | 29 tes lulus. Mencakup akses, autentikasi, pesan, panggilan sisi server, zona Wara, shift, akurasi dan konfirmasi diam. |
| Simulasi API | `backend/tests/test_v10.py` | 21 akun dan sesi unik, 21 thread dengan barrier untuk mulai dan dua putaran pembaruan. Semua pin tersembunyi pada putaran pertama dan lolos pada putaran kedua. Bukan uji 21 HP, beban Neon, atau pengukuran latensi. |
| Simulasi gangguan | Waktu server disimulasikan, jeda 46 detik sejak posisi terakhir | Pin hilang dan waktu terakhir tetap tersedia. Koordinat langsung ditolak. Reset tanpa koordinat dan dua sampel baru mengembalikan pin. Hitungan diam dimulai ulang. Kunci silang, sesi sesudah stop, logout dan jeda siang ditolak. |
| Node dan Vite | `cd frontend && npm run build && node --test tests/wara.test.mjs` | Build selesai dengan peringatan ukuran bundel. Empat tes lulus, termasuk batas pagar, musala, model K6 dan filter V9. |
| JVM JDK 21 | `:app:testDebugUnitTest` | Dua tes lulus untuk pilihan interval dan kecocokan filter Kotlin dengan server. |
| Gradle dan SDK Android | `:app:assembleDebug :app:assembleDebugAndroidTest` | Kedua APK berhasil dikompilasi. APK aplikasi diverifikasi dengan apksigner v2. Manifest min SDK 26, target 35, tanpa izin ACCESS_BACKGROUND_LOCATION. APK instrumentation belum dieksekusi. |
| HTTPS lokal | Uvicorn loopback dengan verifikasi sertifikat dan acuan sintetis | API health, halaman web, login bearer, izin site, peta K6, logout dan login cookie berhasil. Tidak menghubungi Railway atau Neon. |
| Chromium dan Playwright | `bash frontend/tests/run.sh` | Tes chat terenkripsi, DM, grup, lampiran, pergantian perangkat dan penolakan perangkat lama lulus. Perekaman voice note belum diuji langsung. |
| Chromium dan Playwright | `bash frontend/tests/run-calls.sh` | Gagal menunggu status connected dalam 12 detik di calls.cjs baris 152. Percobaan ulang V10 dan pembanding V9 asli 3d823fe juga timeout. Belum dapat menyimpulkan penyebabnya. Pengujian media suara dua arah dan video belum selesai. |

APK debug `id.ppa.radar` versi `10.0-test`, SHA-256 `0171a99db8812ea9569e8b9aa6b9d4b27a24afc0e661ed87f3a3b68b05c3a8b7`. Build ulang dengan kunci debug lain akan menghasilkan checksum berbeda.

## Titik uji V9

Belum dapat mengidentifikasi daftar asli 414 titik beserta hasil acuannya di checkout, cabang remote yang tersedia, riwayat simulator atau file workspace. Uji ulang asli masih tertunda. Aset SVG, data peta, kode proyeksi V9 dan tes geometri sebelumnya tetap utuh.

Terpisah dari data asli, `python mobile/grid.py` membuat 23 × 18 titik sintetis dan tujuh kasus tambahan dengan referensi 0,0. Oracle adalah `wara.approved_point` versi V9. Kotlin cocok pada 421 dari 421 keputusan terima/tolak dan mempertahankan akurasi bacaan yang diterima. Ini memeriksa konsistensi implementasi. Ketelitian tanah, presisi ±10 m dan kebenaran kalibrasi tidak diukur.

## Emulator dan perangkat fisik

**Emulator** belum dijalankan. Akselerasi /dev/kvm tidak tersedia di lingkungan ini. **Perangkat fisik** belum diuji. Daftar ADB kosong. Semua baris berikut masih menunggu verifikasi Android. Catat model, versi OS dan Play Services, waktu WITA, versi build, hasil yang terlihat, selang pembaruan serta peristiwa penghentian tanpa menyimpan lintasan pribadi.

| Skenario | Kriteria uji lapangan |
|---|---|
| Home, minimalkan, tinggalkan radar, tutup browser | Layanan dimulai secara sadar dari aplikasi terbuka. Amati notifikasi dan waktu baru di dashboard independen. |
| WhatsApp atau aplikasi lain 30 menit | Pantau sela pembaruan, perpindahan pin yang didukung GPS dan konfirmasi bila memenuhi syarat. |
| Layar terkunci dan layar padam 30 menit | Ulangi dengan layar padam, periksa notifikasi dan keterlambatan tanpa membangunkan layar. |
| Hapus dari recent apps | Catat apakah OEM mempertahankan layanan. Jika berhenti, pin harus kedaluwarsa dan layanan tidak hidup sendiri. |
| Hemat baterai dan baterai rendah | Bandingkan interval aktual dengan 35 detik, periksa dampak Doze dan akurasi. |
| Putus internet lebih dari 90 detik lalu pulihkan | Pada staging jaringan, pin hilang paling lambat 45 detik, status berubah, tidak ada pengiriman ulang koordinat lama. Dua bacaan aman baru sebelum tampil. |
| GPS mati, izin dicabut, notifikasi dimatikan | Saat GPS mati pin ditarik dan hitungan direset. Pencabutan izin harus menghentikan layanan. Bila proses dibunuh, verifikasi TTL dari admin. |
| Force Stop | Hentikan paksa dari pengaturan. Pastikan tidak ada restart, termasuk saat jaringan kembali. Buka aplikasi dan pastikan perlu persetujuan baru. |
| Tombol aplikasi dan notifikasi, logout, akhir shift, jeda | Pastikan tidak ada pembaruan lanjutan, periksa pencabutan sesi dan perubahan dashboard. |
| Musala, batas pagar dan 20 menit diam | Periksa tidak ada kolom posisi pada sinyal privat. Pastikan waktu privat tidak masuk hitungan dan diam tidak menghasilkan penilaian kerja. |
| 21 HP bersamaan | Gunakan minimal 21 akun dan perangkat berbeda pada staging terpisah. Catat jumlah pin sesuai kelayakan, p95 jeda, HTTP 4xx/5xx dan beban pool DB. |
| 414 titik asli | Cocokkan ID, model, hasil privasi, akurasi dan posisi terhadap acuan sebelum menerima hasil. |

## Konsumsi baterai

Belum ada pengukuran mAh, energi, suhu atau persentase per jam. Sasaran interval 12 detik bergerak, 30 detik diam dan 35 detik saat hemat daya atau baterai ≤20% sudah diuji sebagai logika pemilihan. Waktu aktual ditentukan perangkat. Koneksi gagal dicoba kembali bertahap dari 2 hingga 32 detik.

Gunakan staging HTTPS tanpa USB pengisi daya. Bandingkan periode minimal 30 menit tanpa berbagi dan dengan berbagi pada kondisi layar, jaringan dan rute yang setara. Ulangi untuk bergerak, diam, hemat daya dan jaringan terputus. Ambil `adb shell dumpsys battery` dan `adb shell dumpsys batterystats id.ppa.radar` sebelum dan sesudah, melalui ADB nirkabel pada jaringan uji tepercaya. Catat selisih persentase dibagi durasi jam serta muatan bila tersedia. Pisahkan pemakaian seluruh HP dari estimasi UID dan laporkan juga jumlah sampel aman dan jeda di atas 45 detik.
