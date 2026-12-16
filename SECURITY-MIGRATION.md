# PPA CONNECT — migrasi keamanan

Dasar c21898e. Perubahan di worktree security-upgrade, terpisah dari radar-geografis.
Bundle Git pra-perubahan sudah diverifikasi. Bundle tidak berisi data produksi.

## Sebelum rilis
1. Catat commit, nama database dan jenis storage dari status server. Bekukan penulisan sebentar pada jendela pemeliharaan yang disetujui. Ambil snapshot PostgreSQL privat Railway termasuk tabel objek. Bila penyimpanan lokal atau S3, buat salinan terenkripsi konsisten pada waktu yang sama dengan versi objek dan checksum. Simpan rahasia aplikasi dan VAPID di pengelola rahasia terpisah. Jangan menaruh dump atau kunci dalam repo, tiket, log atau chat.
2. Pulihkan ke lingkungan privat terisolasi tanpa push atau email. Periksa jumlah baris, relasi, sesi, 2FA dan checksum sampel file. Rekam waktu pemulihan dan ID snapshot. Jangan lanjut jika salah satu gagal.
3. Rilis pembaca hash ganda lebih dahulu. Aktifkan penulisan Argon2id setelah semua instance mendukungnya. Login penuh melakukan migrasi bertahap. Jangan mengubah akun pasif dan jangan memaksa reset massal.
4. Tambah tabel terpisah. Uji klien desktop dan HP dengan akun uji, perangkat hilang, pergantian anggota grup, pengiriman bersamaan, tanpa jaringan, audit dan pemulihan. Pastikan batas memori Railway cukup untuk Argon2id. Tinjau dependensi dan integrasi secara independen sebelum mengaktifkan fitur.
5. Pertahankan pesan lama dengan label jelas. Enkripsi ulang riwayat membutuhkan persetujuan peserta, ekspor di perangkat, verifikasi kelengkapan dan kebijakan retensi. Backup lama masih dapat berisi plaintext. Jangan menghapus pesan atau objek. Tidak ada migrasi otomatis ke plaintext saat gagal.
6. Rollback dengan menonaktifkan jalur baru dan mempertahankan pembaca Argon2id, tabel dan data. Jangan kembali ke binary PBKDF2 saja setelah migrasi. Restore snapshot hanya setelah rekonsiliasi tulisan baru dan persetujuan pemilik data.

## Hasil audit cabang main

- React/Vite mengirim isi DM, chat umum, voice note dan lampiran melalui main.jsx. workspace.jsx memakai jalur GroupPost terpisah. Kutipan, pin, edit, forward, pencarian, polling, notifikasi dan pengiriman ulang harus ditinjau per fitur. WS mengirim event chat biasa. Push asli generik.
- FastAPI/SQLAlchemy memakai PostgreSQL di cloud dan SQLite lokal, tabel baru lewat metadata.create_all. Storage mendukung PostgreSQL, S3 dan lokal. Tidak ada integrasi Google Drive di sumber yang diperiksa. Storage produksi aktual belum dikonfirmasi. Data operasional, profil, radar, perusahaan dan admin tetap pada rute lama.
- Login PPA sendiri, cookie HttpOnly Secure SameSite, bearer untuk klien API, TOTP dengan recovery code sekali pakai, sesi bisa dicabut, admin dan membership diperiksa di server. Audit mencatat aktor, aksi, target dan waktu. Limit login masih dalam memori per proses. Uji di staging sebelum memperbanyak worker.
- Hash lama PBKDF2 240000 / 600000 tetap dapat dibaca. Hash baru menggunakan cryptography Argon2id PHC 64 MiB, tiga iterasi, satu lane, maksimal dua operasi per proses. PPA_REHASH_ON_LOGIN=0 menunda konversi saat login saja. Pembuatan akun dan perubahan password langsung memakai Argon2id. Hindari tumpang tindih binary lama saat perubahan password atau pembuatan akun. Jika memerlukan pembaca saja, lakukan cutover terpisah dalam jendela pemeliharaan. Sesi dan peran lama tidak dihapus.
- Validasi permintaan tidak mengembalikan input. Guard menolak penulisan lintas situs dan menambahkan CORP. CSP cloud menolak inline event handler. WASM hanya diizinkan bila pilot diaktifkan di cloud. Tetap gunakan ORM terparameterisasi, jangan render HTML pesan atau nama file.

## Kanal uji dan risiko

Kanal tersedia bila PPA_SEALED_CHAT=1. Image produksi mengaktifkannya secara default. Operator dapat menimpanya dengan PPA_SEALED_CHAT=0 lalu menerapkan ulang layanan aplikasi. Tanpa flag, API menolak akses. Gembok terbuka menjelaskan status chat biasa. Panel terpisah tidak memindahkan atau meneruskan isi ke chat biasa. Pilot mendukung teks pribadi dan grup bernama, satu lampiran per pesan dan satu perangkat aktif per akun. Chat umum, polling, edit, forward, balasan, perekam suara, panggilan, riwayat lama dan file perusahaan tetap pada sistem asli. Tidak ada indikator E2EE global.

- @matrix-org/matrix-sdk-crypto-wasm 19.3.0, Apache-2.0, terkunci di package-lock dengan integritas npm, lisensi disalin ke public. Vite memuat WASM secara dinamis. Web Crypto AES-256-GCM menggunakan kunci acak baru per lampiran, IV acak 96 bit, pengenal pesan sebagai AAD. Nama dan kunci file hanya di dalam Megolm. Biaya tag 16 byte termasuk dalam batas storage 10 MiB. Perangkat memerlukan secure context, IndexedDB, Web Locks dan WASM. Tidak ada homeserver pihak ketiga.
- SDK Matrix menangani Olm, Megolm dan penyimpanan kunci lokal dengan frasa terpisah. Perangkat menyimpan data di origin browser. Cocokkan seluruh sidik jari Ed25519 secara terpisah sebelum percaya. Periksa ulang saat identitas berubah. Penggantian memerlukan password dan 2FA bila aktif. Pemulihan akun menggunakan prosedur PPA yang ada. Kehilangan penyimpanan atau frasa tidak dapat dipulihkan oleh admin. Belum ada transfer riwayat atau escrow kunci. Jangan menggunakan frasa yang sama dengan password akun.
- Sesi Megolm baru setiap pesan, dibagikan lewat Olm ke perangkat tepercaya saja. Pemeriksaan pengirim sesudah dekripsi memakai ID perangkat, kunci Ed25519 dan Curve25519 terverifikasi, ruang, pengirim dan nonce. Riwayat lokal memerlukan kunci lama. Rotasi tidak menjamin forward secrecy seluruh arsip bila perangkat dibobol. Tidak ada penghapusan jarak jauh salinan penerima. Mengganti atau mencabut akun tidak menghapus pesan yang telah dibaca.
- Server masih melihat akun, anggota, ukuran, urutan, ID perangkat, kunci publik dan metadata lalu lintas. Klien dan infrastruktur distribusi JS harus dipercaya. Server tidak bisa memindai malware di file terenkripsi. UI menawarkan unduh saja. Kaji kebijakan lampiran, kapasitas, objek yatim saat transaksi gagal, penanganan prekey habis, konkurensi, replay, penggantian perangkat dan notifikasi sebelum rilis.
- Referensi protokol https://spec.matrix.org/latest/olm-megolm/ dan https://spec.matrix.org/latest/client-server-api/#end-to-end-encryption . Riwayat audit protokol tidak mencakup relay FastAPI ini. npm audit tidak memeriksa seluruh dependensi Rust dalam WASM. Tinjau laporan audit, SBOM transitif, advisori dan lisensi sebelum rilis. Tidak ada pengujian PostgreSQL produksi atau HP fisik.

## Uji lokal

Gunakan Python 3.12 dengan requirements.txt, Node 22+, Chromium dan Playwright (diuji 1.62.1).
Jalankan dari root pada lingkungan lokal terpisah tanpa rahasia produksi.

```sh
(cd backend && PPA_MODE=local python -m unittest discover -s tests -q)
(cd frontend && npm ci && npm audit --omit=dev && npm run build)
PYTHON="$(command -v python)" bash frontend/tests/run.sh
```

Pengujian browser membuat SQLite temporer dan API loopback di port 3812. Jangan ekspos port uji. Empat konteks Chromium menguji penolakan sebelum verifikasi, DM, grup, pembukaan ulang, pemisahan akun, rotasi sesi, ciphertext yang disalin ke akun asing, autentikasi lampiran dan pencabutan anggota. Data uji tidak masuk build produksi. Bundle sumber Git berhasil diklon ulang dan lolos git fsck di c21898e. Operator berhasil memulihkan arsip produksi terenkripsi ke PostgreSQL 18.7 lokal dan melaporkan 2 akun, 8 pesan serta 0 lampiran.

## Backup PostgreSQL tanpa API berbayar

Pemeriksaan Railway pada sesi ini menemukan satu volume Postgres, tanpa backup terdaftar, jadwal atau PITR. Konektor menyebut backup manual fitur Pro. Penyimpanan inkremental dapat dikenai biaya. Tidak ada operasi tulis Railway. Periksa ulang status menjelang migrasi.

Jalankan ops/pg-backup.sh pada host Linux tepercaya yang sudah memiliki akses database, tanpa membuka port baru. Diperlukan Bash, coreutils, pg_dump dan psql yang kompatibel dengan versi server, serta GnuPG. Konfigurasikan PGHOST, PGUSER dan PGDATABASE ke database PPA. Gunakan PGPASSFILE berizin 0600 yang dikelola operator. Gunakan soket privat lokal atau PGSSLMODE=verify-full dengan CA dan nama host yang valid. Bila koneksi internal belum bisa memverifikasi sertifikat, siapkan rute yang tervalidasi dahulu. Jangan mengekspos database atau menyalin kredensial ke chat.

Gunakan direktori privat 0700 di luar repo. Impor kunci publik penerima yang dipercaya, cocokkan fingerprint melalui saluran terpisah. Simpan private key pemulihan di luar server. Skrip menyalurkan dump langsung ke GPG dan mencetak SHA-256 hanya setelah berhasil. Simpan checksum di tempat terpisah. Arsip mencakup satu database termasuk ppa_private_objects bila digunakan. File di luar database, peran global dan rahasia server perlu backup terpisah.

```bash
ops/pg-backup.sh "$FINGERPRINT_PUBLIK" "$DIREKTORI_PRIVAT"
```

Pulihkan hanya pada host terisolasi ke database kosong baru yang sudah diverifikasi untuk uji. Periksa checksum dan identitas sumber arsip sebelum pemulihan. Ganti konfigurasi koneksi ke host uji, jangan gunakan kredensial produksi. Pemulihan contoh ini mengabaikan pemilik dan ACL asli, jadi pastikan uji akses terpisah.

```bash
set -euo pipefail
gpg --batch --decrypt "$ARSIP_UJI" | pg_restore --single-transaction --exit-on-error --no-owner --no-privileges --dbname=ppa_restore
```

Hasil uji lokal PostgreSQL 16.2 melalui soket privat dengan akun sintetis dan PPA_STORAGE=postgres. Empat konteks Chromium lulus tes kanal, termasuk penolakan salinan ciphertext, modifikasi lampiran dan pencabutan anggota. Setelah pemulihan, data seluruh 36 tabel dan nilai 23 sequence identik. Tidak ada data produksi yang disalin. Ini tidak memverifikasi pemulihan Railway, hak akses PostgreSQL produksi atau penyimpanan objek eksternal.
