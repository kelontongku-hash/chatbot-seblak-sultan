# Chatbot Web Seblak Sultan — Python Flask, 100% Lokal

Chatbot resto berbasis web: Flask di belakang, halaman chat minimalis di depan.
Semua jawaban dihitung **sepenuhnya lokal** dari dokumen pengetahuan (RAG TF-IDF),
dataset Q&A, dan daftar harga — tanpa AI, tanpa internet, tanpa API key.

## ⚠️ CARA MEMBUKA YANG BENAR

**JANGAN** buka file `templates/index.html` langsung dari File Explorer — halaman itu
butuh server Flask untuk bicara.

1. **Jalankan server:**
   ```bash
   cd folder-proyek-ini
   python app.py
   ```

2. **Buka browser** ke:
   ```
   http://localhost:5000        ← halaman chat
   http://localhost:5000/admin  ← panel admin
   ```

## 📦 Instalasi

```bash
pip install -r requirements.txt
python app.py
```

Saat pertama jalan, aplikasi membuat `config.json` otomatis (secret key sesi +
hash password admin default `admin123` — **segera ubah di panel admin**).

## 🎯 Fitur Utama

### 1. Mesin Jawaban Lokal

- Jalur jawaban berurutan: **sapaan → intent Q&A (`data/qa.json`) → dokumen RAG (`rag/`) → fallback sopan**
- Penelusuran dokumen pakai TF-IDF dengan stopwords Indonesia + Inggris
- Berkas pengetahuan didukung: `.txt`, `.md`, `.pdf`, `.docx`
- Menambah pengetahuan = menambah seksi `## Pertanyaan?` di dokumen — tidak menyentuh kode
- Jawaban dari dokumen otomatis dirapikan: judul internal (`## ...`) tidak ditampilkan ke pelanggan

### 2. Pemesanan Otomatis (Order Engine) 🍲

Chatbot **mencatat pesanan**, **mengulangnya**, **menghitung total**, dan
**mengarahkan pembayaran ke kasir** — semuanya deterministik.

```
Pelanggan : mau 2 seblak seafood sama es teh manis
Bot       : Siap Kak! 😊 Pesanan Kakak saya catat:
            • Seblak Seafood — 2 porsi × Rp 25rb = Rp 50rb
            • Es Teh Manis — 1 gelas × Rp 5rb = Rp 5rb
            ──────────
            Total: Rp 55rb
            Sudah benar? Jawab *OK* atau *Baik* ya.

Pelanggan : ok
Bot       : Siap Kak! ✅ Pesanan resmi dicatat: ... TOTAL Rp 55rb
            Silakan bayar ke kasir — tunai, kartu, atau QRIS.
```

**Yang dikenali (bahasa sehari-hari):**

| Perintah pelanggan | Aksi |
|---|---|
| `2 seblak seafood sama es teh manis` | Tambah multi-item sekaligus |
| `seblak level 2 3 porsi` | Nama menu + level + jumlah |
| `dua porsi mandu goreng` | Jumlah pakai kata bilangan |
| `seblak` → `seafood` → `2 ya` | Bot ingat konteksnya, jawaban singkat cukup |
| `eh jadi 3` / `yang tadi 2` | Ubah jumlah item yang dibahas |
| `es tehnya yang lemon` | Sufiks `-nya` dikenali, pesanan tidak ganda |
| `gak usah deh bobanya` | Batal sebagian (hapus satu item) |
| `meja 12` | Nomor meja dicatat & muncul di struk |
| `ok` / `baik` / `setuju` | Konfirmasi → struk + arah bayar kasir |
| `berapa totalnya` | Rincian + total |
| `batal` / `gak jadi` | Batalkan seluruh pesanan |
| `mau pesan lagi` (tanpa nama menu) | Bot bertanya mau tambah apa |
| `halo` / `makasih` di tengah pesanan | Diterima ramah, keranjang tidak rusak |

**Kenapa tidak terasa kaku:** kalimat punya banyak varian acak (tidak pernah
kembar dua kali berturut), struk penuh hanya muncul di momen penting, dan
keranjang disimpan per sesi browser (cookie anonim, TTL 2 jam di
`data/orders.json` → `tuning.cart_ttl_seconds`).

**Mengubah menu / kalimat / kata kunci:** semuanya data —
`data/prices.json` (menu, harga, alias), `data/orders.json` (`messages`,
`words`, `quick_replies`, `tuning`).

### 3. Aturan Satu Sumber Harga

Harga hanya ada di **`data/prices.json`**. Dokumen `rag/` sengaja tanpa angka.

- `qa.json` → placeholder `{harga:seblak}`, `{harga:semua}`
- `answer_local()` → tabel harga otomatis ditempel bila jawaban belum memuat angka
- Struk, jawaban harga per menu, dan daftar harga semuanya dari satu sumber

Ganti harga → edit satu berkas → semua ikut benar.

### 4. Aturan Anti-Karang Menu

Bot hanya bicara dari data. Pelanggan menyebut menu yang tidak ada
("nasi goreng", "gado-gado") → dijawab jujur *"belum ada di menu kami"*
lalu ditawarkan alternatif — bukan angka perkiraan atau menu karangan.

| Lapis | Letak | Tugas |
|---|---|---|
| 1. Penjaga katalog | `order_store.handle()` | Nama tak dikenal (pesan/tanya/stok/harga) → "belum ada di menu" |
| 2. Sumber tunggal | `rag/*.md` + `qa.json` + `prices.json` | Tidak ada data → jawaban "tidak ada di data resmi", bukan karangan |
| 3. Determinisme | `order_store.handle()` | Total, struk, dan "sudah bayar" selalu dari Python + `prices.json` |

Pesanan campuran (`mau 1 seblak seafood sama gado-2`): yang sah dicatat,
yang tidak dikenal disebutkan apa adanya.

### 5. Tema Seblak Sultan

Header ber-brand 🌶️ Seblak Sultan ("Resto Keluarga Halal · Buka 10.00–22.00")
dan 3 tema warna:

- 🌶️ **Pedas** (bawaan) — charcoal hangat, aksen merah-oranye
- ☕ **Manis** — krem sepia, aksen burgundy & emas
- 🍹 **Segar** — hijau pekat, aksen mint & lime

Pilihan tema tersimpan di browser (`localStorage`).

### 6. Riwayat Percakapan & Siklus Sesi

- Riwayat disimpan server per sesi di `data/chats/<chat_id>.json` —
  **refresh, buka tab baru, atau restart server** percakapan tampil kembali
  lewat `GET /api/chat/history`
- Cookie sesi bertahan 30 hari; riwayat kedaluwarsa otomatis
  (`chat_history_ttl_hours`, default 24 jam; maksimal `chat_history_max_messages`)

| Sesi dianggap baru bila… | Perilaku |
|---|---|
| Pesanan selesai (`sudah bayar` → terima kasih) | Pesan berikutnya langsung mulai bersih (riwayat + keranjang) |
| Menganggur > `session_idle_minutes` (default 20) | Dianggap pengunjung baru |
| Tombol **Chat Baru** ditekan | Reset manual seketika (`POST /api/chat/clear`) |

Jawaban fasilitas (musholla, toilet, WiFi, parkir, dll.) tidak bergantung
memori sesi — dibaca ulang dari data, jadi sesi baru tetap terjawab benar.

### 7. Panel Admin

`http://localhost:5000/admin` — password default `admin123` (segera ubah!)

- **Tab RAG:** upload/hapus file pengetahuan, lihat jumlah chunk per file
- **Tab Akun:** ubah password admin

## 🔧 Konfigurasi

Semua penyesuaian lewat berkas data — tidak ada provider/API key:

| Berkas | Isi |
|---|---|
| `rag/*.md` | Tanya-jawab pengetahuan (seksi `## Pertanyaan?`) — sumber utama jawaban |
| `data/qa.json` | Lapisan intent opsional (keyword → jawaban); isi `[]` bila semua lewat dokumen |
| `data/prices.json` | DAFTAR HARGA resmi + alias menu (sumber tunggal Rupiah) |
| `data/orders.json` | Kalimat, kata kunci & tuning mesin pesanan |
| `data/greetings.json` | Sapaan → balasan |
| `data/engine.json` | Angka tuning: `top_k`, `min_score`, `chunk_size`, `session_idle_minutes`, dsb |
| `data/stopwords.txt` | Stopwords pencarian |
| `config.json` | Dibuat otomatis: secret key, hash password, `order_enabled` — jangan di-commit |

## 📁 Struktur

```
chatbot-seblak-sultan/
├── app.py                 # Server Flask: chat, riwayat sesi, admin
├── rag_engine.py          # RAG: parsing, chunking, TF-IDF, jawaban lokal
├── order_store.py         # Order engine: keranjang, total, konfirmasi
├── chat_store.py          # Persistensi riwayat + status sesi per chat_id
├── data_store.py          # Jembatan tunggal kode -> data/
├── data/                  # Semua bahasa & tuning (terpisah dari kode)
├── rag/                   # Dokumen pengetahuan (tanpa angka harga)
│   └── seblak-sultan.md   # Menu, fasilitas, pembayaran, WiFi, kebijakan
├── static/
│   ├── js/                # chat.js (logika + restore riwayat), admin.js
│   └── css/               # base.css + 3 tema (pedas, manis, segar)
├── templates/             # index.html (chat), admin.html
├── config.example.json    # Contoh struktur config
└── requirements.txt       # flask, pypdf, python-docx
```

## ❓ FAQ

**Q: Butuh internet / API key?**
Tidak. Semua jawaban dihitung lokal dari `rag/`, `data/`, dan `prices.json`.
`pypdf` & `python-docx` hanya untuk membaca file pengetahuan yang di-upload.

**Q: Bagaimana menambah pengetahuan chatbot?**
Tambah seksi `## Pertanyaan?` + satu paragraf jawaban di `rag/seblak-sultan.md`
(aturnya: pertanyaan sebagai judul, satu topik per paragraf, ±400 karakter,
tanpa angka harga). Upload juga bisa lewat panel admin. Perubahan manual di
`rag/` butuh restart `python app.py`.

**Q: Chatbot tidak merespons / stuck "sedang mengetik"?**
Cek Console browser (F12). Biasanya: server belum jalan, atau halaman dibuka
langsung dari file (`file:///`) — harus lewat `http://localhost:5000`.

**Q: Kenapa "mau seblak" malah ditanya balik?**
Disengaja — "seblak" punya banyak varian, bot memastikan dulu supaya tidak
salah catat. Daftar kata ambigu: `data/prices.json` → `kata_umum`.

**Q: Riwayat chat disimpan di mana? Aman?**
Di `data/chats/<chat_id>.json` — kunci hanya ID acak di cookie anonim, tanpa
nama/telepon pelanggan. Folder ini di-`.gitignore` dan riwayat kedaluwarsa
otomatis (24 jam). Hapus folder = semua sesi mulai dari nol.

**Q: Bisa dipakai untuk usaha lain?**
Strukturnya generik: ganti isi `rag/`, `data/prices.json`, `data/greetings.json`,
dan (opsional) `data/qa.json` — kode tidak perlu disentuh.

## 🛡️ Keamanan

- Password admin di-hash SHA-256 di `config.json` (tidak di-commit — ada di `.gitignore`)
- `config.json` juga menyimpan secret key penanda cookie sesi; ganti file = semua sesi & login admin ter-reset
- Upload dibatasi ekstensi (`.txt/.md/.pdf/.docx`) + nama file di-`secure_filename`
- Pesan frontend di-escape (anti-XSS); balasan bot hanya merender tanda tebal `*...*`
- `data/chats/` di-`.gitignore` — percakapan pelanggan tidak pernah ikut ke repository

**Rekomendasi:** ubah password default `admin123` setelah instalasi, dan untuk
produksi jalankan lewat WSGI server (mis. `waitress`/`gunicorn`), bukan Flask dev server.

## 📝 Lisensi

Project ini bebas digunakan untuk keperluan pembelajaran.
