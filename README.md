<p align="center"><img src="web/public/muse2gate-logo-tight.png" alt="Logo muse2gate" width="140" /></p>

<h1 align="center">muse2gate</h1>

<p align="center">Gateway self-hosted untuk menghubungkan Muse ke WhatsApp, Telegram, konsol web, dan API yang kompatibel dengan OpenAI serta Anthropic.</p>

<p align="center">
<a href="README.md">Bahasa Indonesia</a> | <a href="README.en.md">English</a>
</p>

<p align="center">
<img alt="Versi 0.13.0" src="https://img.shields.io/badge/Versi-0.13.0-7E172D.svg?style=flat-square" />
<img alt="Lisensi MIT" src="https://img.shields.io/badge/License-MIT-687A3A.svg?style=flat-square" />
<img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-7A1226.svg?style=flat-square" />
<img alt="Docker Compose" src="https://img.shields.io/badge/Docker-Compose-8F1D33.svg?style=flat-square" />
</p>

> [!WARNING]
> muse2gate bukan produk resmi Meta atau Muse dan tidak berafiliasi dengan Meta. Layanan ini menggunakan jalur tidak resmi yang dapat berhenti bekerja sewaktu-waktu apabila protokol upstream berubah. Gunakan akun pribadi Anda sendiri dengan penuh tanggung jawab.

## Gambaran Umum

muse2gate berjalan sebagai satu layanan lokal yang menjembatani akun Muse yang sudah terautentikasi ke berbagai kanal dan aplikasi lain:

<p align="center"><img src="assets/readme/alur.svg" alt="Alur muse2gate: akun Muse ke muse2gate, lalu ke WhatsApp, Telegram, web, API, dan ACP" width="860" /></p>

Seluruh respons tetap dihasilkan oleh akun Muse Anda sendiri; muse2gate hanya bertugas meneruskan pesan, mengelola sesi, menangani persetujuan, dan menyediakan antarmuka yang konsisten:

- **WhatsApp** melalui WhatsApp Cloud API resmi (webhook). Untuk kebutuhan grup atau nomor pribadi, Anda dapat menjalankan bot WhatsApp terpisah yang memanggil API muse2gate; muse2gate sendiri tidak login langsung ke nomor WhatsApp pribadi.
- **Telegram** melalui bot Telegram pribadi yang meneruskan percakapan ke Muse.
- **Discord, Slack, LINE, Feishu/Lark, DingTalk, WeCom, Matrix, dan QQ** mengikuti pola yang sama melalui bot resmi masing-masing platform.
- **Konsol Web** dengan fitur chat web, pengelolaan multi-akun, pemantauan kuota, statistik 7 hari, stok konten, dan pengaturan sistem.
- **API Kompatibel OpenAI & Anthropic** agar aplikasi, bot, atau alat pihak ketiga dapat memanggil Muse menggunakan standar `/v1`.

## Tampilan Konsol

Konsol web menggunakan palet dasar **Arsip Marun** (marun logo `#7E172D` dan kertas `#FAF6EF`) dengan dukungan mode terang, gelap, serta mengikuti sistem. Anda juga dapat menyesuaikan **5 tema hero otomatis berdasarkan jam** (`Pagi`, `Siang`, `Sore`, `Senja`, `Malam`) dan **warna aksen HEX bebas**.

<p align="center">
<img src="assets/readme/konsol-desktop.png" alt="Konsol muse2gate di desktop" width="640" />
<img src="assets/readme/konsol-hp.png" alt="Konsol muse2gate di HP" width="220" />
</p>

*Tangkapan layar di atas diambil dalam mode mock.*

Melalui konsol web, Anda dapat melakukan login akun Muse, mengatur alokasi akun per kanal/kunci API, memantau radar status dan kuota, mengelola persetujuan otomatis maupun manual, memeriksa statistik 7 hari, mengelola stok template prompt, hingga membuat backup terenkripsi. Bahasa bawaan konsol adalah Bahasa Indonesia dan dapat diganti ke Bahasa Inggris lewat tombol `ID | EN`.

## Fitur Utama

### Multi-Akun & Pemantauan
- Pengelolaan banyak akun Muse dengan isolasi sesi dan alokasi per kanal maupun per kunci API.
- **Radar status 5 keadaan** di halaman Akun: *Bekerja*, *Selesai*, *Menunggu*, *Tidur*, dan *Belum terbaca*.
- **Pengurutan akun berdasarkan sisa kuota** serta indikator **token tambahan** langsung di kartu akun.
- **Mode Pantau multi-akun** di halaman Overview untuk melihat status, kuota, dan status auto-approve seluruh akun dalam satu tampilan grid.
- **Statistik 7 hari** berupa grafik batang dan ringkasan angka (persetujuan otomatis, tertahan manual, tertahan pembelian, gagal, dan push).

### Persetujuan Otomatis (Auto-Approve)
Kartu persetujuan dari Muse diproses langsung dari server tanpa memerlukan tab `muse.ai` terbuka:
- **Mode YOLO**: menyetujui semua kartu persetujuan secara otomatis, kecuali kartu checkout/pembelian.
- **Aturan tepercaya (`trusted_sites`, `trusted_actions`, `trusted_chats`)**: hanya menyetujui kartu yang cocok dengan situs, aksi, metode konektor, atau ID sesi tertentu. Nilai kosong berarti nonaktif.
- **Allowlist metode konektor**: `MUSE_AUTO_APPROVE_TRUSTED_ACTIONS` mendukung sintaks `connector:method` (contoh: `facebook_cli:comment.add,cloudflare_cli:*`) untuk kontrol izin yang lebih terperinci.
- **Kompatibel format bersarang**: deteksi konektor membaca baik format datar maupun format bersarang asli `pending_approvals` (`payload.connector_payload.host`, `display.display_name`, `display.permission_question.connector`, `scope.resume_kind`).
- **Kecepatan polling hingga `0.2` detik**: `MUSE_WATCH_INTERVAL_SEC` dapat diatur antara `0.2` hingga `60` detik (bawaan `2.5` detik).
- **Tester Aturan Auto-Approve**: tersedia langsung di halaman Persetujuan untuk menguji kartu approval terbaru terhadap aturan aktif.
- **Proteksi pembelian**: kartu checkout dan pembelian tidak pernah disetujui otomatis, termasuk saat mode YOLO aktif.

### Kanal, API, Media, & Personalisasi
- **11 platform chat**: WhatsApp, Telegram, Discord, Slack, LINE, Feishu/Lark, DingTalk, WeCom, Matrix, QQ OneBot v11, dan QQ Bot resmi.
- **Grup multi-Muse** dengan mention `@`, relay berurutan, mode paralel, multi-putaran, dan ringkasan moderator.
- **API kompatibel OpenAI** (Chat Completions & Responses) dan **Anthropic** (Messages), sesi logis, unggah berkas teks, dan client-side tools.
- **Jembatan ACP v1** untuk IDE yang mendukung, baik koneksi lokal maupun Docker jarak jauh.
- **Multimodal**: media, transkripsi suara (STT), dan text-to-speech (TTS) dari beberapa penyedia.
- **Stok Konten & Template Prompt**: simpan, cari, salin, hapus, ekspor, dan impor template prompt berfolder (JSON) langsung di konsol.
- **Backup & Restore Terenkripsi**: ekspor/impor aturan auto-approve, interval polling, dan stok konten dalam satu berkas JSON terenkripsi **AES-256-GCM + Scrypt**.
- **Tema Hero & Aksen Bebas**: 5 tema waktu lokal (`Pagi`, `Siang`, `Sore`, `Senja`, `Malam`) dengan opsi otomatis/manual serta pemilih warna HEX.
- **Proksi keluar per layanan** dan mode `PROXY_ONLY` untuk memblokir lalu lintas keluar tanpa proksi yang valid.
- **Pembaruan online** dari konsol jika overlay updater diaktifkan.

## Prasyarat

Pilih salah satu metode instalasi:
- **Docker** dan **Docker Compose v2**, atau
- **Python 3.11+**, **Node.js 22+**, **`uv`**, serta Chrome atau Edge untuk login browser lokal.

Anda juga memerlukan akun Muse pribadi. Jika konsol atau webhook akan diakses dari internet, siapkan domain dan HTTPS/WSS.

## Mulai Cepat dengan Docker

Clone repositori dan salin berkas konfigurasi:

```bash
git clone https://github.com/h4rcakedv/muse2gate.git
cd muse2gate
cp .env.example .env
```

Atur `ADMIN_TOKEN` di `.env` dengan token acak yang kuat. Bahasa bawaan sistem sudah diatur ke Bahasa Indonesia:

```dotenv
MUSE2GATE_LANGUAGE=id
```

Bangun dan jalankan layanan dari source lokal:

```bash
docker compose up -d --build
```

Buka `http://127.0.0.1:8080/cookie`, masuk menggunakan token admin, lalu hubungkan akun Muse Anda. Untuk dukungan transkode audio/video menggunakan FFmpeg, atur `INSTALL_FFMPEG=true` sebelum proses build.

Pada Linux, tersedia pula skrip instalasi lokal setelah repositori di-clone:

```bash
bash install.sh --dir /opt/muse2gate --port 8080 --yes
```

Selalu periksa skrip instalasi dari repositori lokal sebelum dijalankan.

## Menjalankan dari Source

```bash
(cd web && npm ci && npm run build)
uv run --locked muse2gate run --host 127.0.0.1
```

Perintah lama `muse-connect` tetap tersedia sebagai alias demi kompatibilitas. Untuk pengembangan tanpa akun Muse asli, jalankan mode mock:

```bash
(cd web && npm ci && npm run build)
uv run --locked muse2gate run --mock --host 127.0.0.1 --port 8080
```

Pada Windows, jalankan `start-browser.cmd` untuk membangun konsol dan memulai layanan lokal.

## Konfigurasi Utama

Daftar lengkap variabel tersedia di [`.env.example`](.env.example). Variabel terpenting:

| Variabel | Fungsi |
| --- | --- |
| `ADMIN_TOKEN` | Token autentikasi konsol web dan API manajemen. Wajib menggunakan nilai acak yang kuat. |
| `MUSE2GATE_LANGUAGE` | Bahasa bawaan sistem (`id` atau `en`). |
| `API_KEYS` | Kunci klien untuk endpoint `/v1`, dipisahkan dengan koma, spasi, atau baris baru. |
| `MUSE_CONNECT_HOST` / `MUSE_CONNECT_PORT` | Alamat dan port backend. |
| `MUSE_CONNECT_DATA_DIR` | Direktori data, database SQLite, dan sesi. Bawaan: `./data`. |
| `MUSE_WATCH_INTERVAL_SEC` | Interval polling dalam detik (`0.2`–`60`, bawaan `2.5`). Turunkan ke `0.5` atau `0.2` untuk auto-approve lebih cepat. |
| `MUSE_YOLO_MODE` | Mengaktifkan persetujuan otomatis untuk seluruh kartu non-pembelian. |
| `MUSE_AUTO_APPROVE_TRUSTED_SITES` | Daftar domain tepercaya yang dipisahkan koma (contoh: `github.com,facebook.com`). |
| `MUSE_AUTO_APPROVE_TRUSTED_ACTIONS` | Daftar kata kunci aksi atau metode konektor (contoh: `facebook_cli:comment.add,cloudflare_cli:*`). |
| `MUSE_AUTO_APPROVE_TRUSTED_CHATS` | Daftar ID sesi/chat yang dipercaya. |
| `MUSE_BROWSER_LOGIN` | Mode login browser: `auto`, `cdp`, `embedded`, `chrome`, `edge`, `docker`, atau `off`. |
| `PROXY_ENABLED` / `PROXY_ONLY` | Mengaktifkan proksi keluar dan memblokir koneksi langsung tanpa proksi valid. |
| `UPDATE_CHECK_REPO` | Repositori sumber pemeriksaan pembaruan. Bawaan: `h4rcakedv/muse2gate`. |

Jangan pernah melakukan commit terhadap berkas `.env`, cookie, token, database sesi, atau arsip backup.

## Referensi API

Base URL kompatibel OpenAI berada di `http://127.0.0.1:8080/v1`, sedangkan endpoint Messages kompatibel Anthropic berada di `http://127.0.0.1:8080/v1/messages`. Model yang tersedia meliputi `muse-side`, `muse-main`, dan `muse-ephemeral`.

```bash
curl http://127.0.0.1:8080/v1/chat/completions \
  -H "Authorization: Bearer $MUSE_API_KEY" \
  -H "Content-Type: application/json" \
  -H "Accept-Language: id-ID" \
  -d '{"model":"muse-side","messages":[{"role":"user","content":"Halo"}]}'
```

### Endpoint Manajemen Tambahan (v0.13.0)

Seluruh endpoint di bawah ini memerlukan autentikasi `ADMIN_TOKEN`:

| Metode & Path | Fungsi |
| --- | --- |
| `GET /api/approvals/recent-test` | Menguji kartu approval terbaru terhadap aturan auto-approve aktif. |
| `GET /api/stats/summary` | Mengembalikan ringkasan dan grafik harian aktivitas approval 7 hari terakhir. |
| `GET /api/contents` | Membaca daftar stok konten dan template prompt. |
| `PUT /api/contents` | Menyimpan daftar stok konten dan template prompt. |
| `POST /api/backup/export-encrypted` | Mengekspor aturan auto-approve, interval polling, dan stok konten terenkripsi (AES-256-GCM + Scrypt). |
| `POST /api/backup/import-encrypted` | Memulihkan berkas backup terenkripsi menggunakan password yang sesuai. |

Bahasa pesan kesalahan API mengikuti urutan `X-Muse2Gate-Language`, lalu `Accept-Language`, lalu bahasa bawaan sistem. Dokumentasi API lengkap tersedia di [`docs/API.md`](docs/API.md) dan [`docs/API.en.md`](docs/API.en.md).

## Keamanan

- Jalankan sebagai layanan pribadi. Jangan membuka akses konsol ke internet tanpa `ADMIN_TOKEN` yang kuat dan HTTPS/WSS.
- Cookie sesi Muse setara dengan kredensial login. Jangan membagikan cookie, isi direktori `data/`, profil browser, atau berkas backup.
- Batasi akses jaringan menuju konsol, webhook, ACP jarak jauh, dan socket Docker updater.
- Perlakukan seluruh token bot dan kunci API sebagai rahasia. Segera lakukan rotasi token apabila pernah terekspos.
- Aktifkan `PROXY_ONLY=true` hanya setelah rute proksi diverifikasi berjalan normal.

## Backup, Pemulihan, dan Pembaruan

Terdapat dua opsi pencadangan:
1. **Backup terenkripsi melalui konsol web** (Overview → *Backup & Restore Terenkripsi*) untuk menyimpan aturan auto-approve, interval polling, dan stok konten dalam satu berkas JSON berpassword.
2. **Backup penuh direktori data** saat layanan dihentikan, terutama database SQLite dan folder sesi Muse CLI di dalam `data/`.

Untuk memperbarui dari source:

```bash
git pull
docker compose up -d --build
```

Overlay `docker-compose.updater.yml` memungkinkan pembaruan satu klik dari konsol melalui Watchtower. Karena overlay ini memberikan akses ke socket Docker, aktifkan hanya jika Anda memahami risikonya dan telah mengisi `UPDATE_WEBHOOK_SECRET` dengan token acak yang kuat.

## Pemecahan Masalah

- **Login browser gagal**: periksa nilai `MUSE_BROWSER_LOGIN`, ketersediaan Chrome/Edge atau kontainer `muse-browser`, serta kebutuhan HTTPS untuk akses jarak jauh.
- **Akun terputus**: lakukan login ulang dari halaman Akun. Pastikan direktori `data/` telah dicadangkan sebelum melakukan perubahan.
- **Auto-approve tidak memproses kartu konektor**: gunakan panel **Tester Aturan Auto-Approve** di halaman Persetujuan untuk memeriksa `hosts`, `connector_method`, dan alasan penahanan (`purchase` atau `untrusted`).
- **API mengembalikan 401/403**: periksa `API_KEYS`, header `Authorization` atau `x-api-key`, serta alokasi akun untuk kunci tersebut.
- **Proksi gagal**: validasi URL proksi dan `NO_PROXY`, lalu uji secara lokal dengan menonaktifkan `PROXY_ONLY` sementara.
- **Port sudah digunakan**: ubah `MUSE_CONNECT_HOST_PORT` pada Docker atau gunakan opsi `--port` pada CLI.
- **Pemeriksaan log**: jalankan `docker compose logs -f muse-connect`. Samarkan seluruh token, cookie, dan kunci sebelum membagikan log.

## Pengembangan

Struktur repositori utama:

```text
src/muse_connect/   backend Python, kanal, API, ACP, dan lokalisasi
web/                konsol React, Vite, dan TypeScript
tests/              pengujian backend
docs/               dokumentasi API dan catatan desain
```

Nama paket internal Python tetap `muse_connect` dan lokasi direktori data dipertahankan demi kompatibilitas dengan sesi serta database lama. Nama tampilan, CLI utama, dan repositori menggunakan `muse2gate`.

```bash
uv run --locked pytest
uv run --locked ruff check src tests
(cd web && npm test && npm run typecheck && npm run build)
```

---

<sub>Berbasis [MuseConnect](https://github.com/znc15/MuseConnect) oleh znc15 dan kontributornya; lihat [LICENSE](LICENSE) dan [`web/THIRD_PARTY.md`](web/THIRD_PARTY.md).</sub>
