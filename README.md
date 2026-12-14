# Chatbot Web dengan Backend Python + Frontend Minimalis Bertema Musik

Chatbot ini adalah aplikasi berbasis web yang dibangun dengan Python Flask. Chatbot menjawab pertanyaan sepenuhnya dari dokumen pengetahuan lokal (RAG + Q&A + daftar harga) — tanpa AI, tanpa internet, tanpa API key.

## ⚠️ CARA MEMBUKA YANG BENAR

**JANGAN** buka file `templates/index.html` langsung dari File Explorer!

Cara yang benar:

1. **Jalankan server Flask:**
   ```bash
   cd E:\Codex\Chatbot-tugas
   python app.py
   ```

2. **Buka browser** dan ketik di address bar:
   ```
   http://localhost:5000
   ```

3. Untuk admin panel:
   ```
   http://localhost:5000/admin
   ```

## 📦 Instalasi

```bash
# Install dependencies
pip install -r requirements.txt

# Jalankan server
python app.py
```

Server akan berjalan di `http://localhost:5000`

## 🎯 Fitur Utama

### 1. **Mesin Jawaban Lokal (100% tanpa AI)**
- Chatbot menjawab dari dokumen pengetahuan di `rag/` (txt/md/pdf/docx)
- Berjalan 100% lokal — tanpa internet, tanpa API key, tanpa langganan
- Menggunakan TF-IDF untuk scoring relevansi + intent Q&A di `data/qa.json`
- Semua pertanyaan-jawaban ditulis sebagai seksi `## Pertanyaan?` di file RAG,
  jadi menambah pengetahuan baru = menambah seksi di dokumen, bukan kode
- *Catatan: dulu ada fitur AI multi-provider; sudah dihapus. Versi lamanya
  ada di folder `_removed-ai/` bila sewaktu-waktu ingin ditinjau lagi.*

### 3. **Tema Seblak Sultan**
Tampilan chatbot menyesuaikan konteks resto: header ber-brand **Seblak Sultan** (logo cabai, tagline "Resto Keluarga Halal · Buka 10.00–22.00"), placeholder input mengajak memesan, dan 3 tema warna yang bisa diganti:
- 🌶️ **Pedas** (bawaan) — charcoal hangat, aksen cabai merah-oranye
- ☕ **Manis** — krem sepia, aksen burgundy & emas (kopi susu gula aren)
- 🍹 **Segar** — hijau pekat, aksen mint & lime (minuman dingin)

Pilihan tema tersimpan di browser (`localStorage`).

### 4. **Pemesanan Otomatis (Order Engine)** 🍲

Chatbot bisa **mencatat pesanan pelanggan**, **mengulangi pesanannya**, **menghitung total harga**, dan **mengarahkan pembayaran ke kasir**.

Alur percakapan:

```
Pelanggan : mau 2 seblak seafood sama es teh manis
Bot       : Siap Kak! 😊 Pesanan Kakak saya catat:
            • Seblak Seafood — 2 porsi × Rp 25rb = Rp 50rb
            • Iced Tea Lemon M — 1 cup M × Rp 10rb = Rp 10rb
            ──────────
            Total: Rp 60rb
            Sudah benar? Jawab *OK* atau *Baik* ya.

Pelanggan : tambah 1 kopi susu gula aren
Bot       : Oke Kak, saya tambahkan: ... Total: Rp 73rb
            Sudah benar? Jawab *OK* atau *Baik* ya.

Pelanggan : ok
Bot       : Siap Kak! ✅ Pesanan Kakak resmi saya catat: ...
            TOTAL  Rp 73rb
            Silakan bayar ke kasir ya, Kak — bisa tunai, kartu
            debit/kredit, atau QRIS di layar kasir.
```

**Yang dikenali chatbot (bahasa sehari-hari):**

| Perintah pelanggan | Aksi |
|---|---|
| `2 seblak seafood sama es teh manis` | Tambah pesanan (multi-item, sekaligus) |
| `seblak level 2 3 porsi` | Nama menu + level + jumlah |
| `dua porsi mandu goreng` | Jumlah memakai kata bilangan |
| `seblak` → `seafood` → `2 ya` | Bot ingat pertanyaannya, pelanggan boleh jawab singkat |
| `eh jadi 3` / `yang tadi 2` | Ubah jumlah pesanan yang sedang dibahas |
| `es tehnya yang lemon` | Sufiks `-nya` dikenali, dan tidak menggandakan pesanan |
| `gak usah deh bobanya` | Batal sebagian (hapus boba saja) |
| `meja 12` | Nomor meja dicatat & muncul di struk |
| `ok` / `baik` / `oke yang itu` / `setuju` | Konfirmasi → total + bayar ke kasir |
| `berapa totalnya` / `cek tagihan` | Tampilkan rincian + total |
| `hapus seafood` | Hapus satu baris pesanan |
| `kurangi 1 tteokbokki` | Kurangi jumlah |
| `batal` / `gak jadi` | Batalkan seluruh pesanan |
| `mau seblak` (belum spesifik) | Bot tanya balik: "Untuk seblak, mau yang mana ya Kak?" |
| `halo` / `makasih` (di tengah pesanan) | Diterima ramah, **keranjang tidak rusak** |

**Penting:** total harga **selalu dihitung Python** dari `data/prices.json` — bukan tebakan model apa pun. Angka di struk, jawaban harga, dan konteks adalah satu sumber yang sama, jadi tidak mungkin beda.

**Kenapa tidak terasa kaku:**

1. **Bot mengingat kalimat pertanyaannya sendiri** — setelah menanyakan "Seblaknya mau yang mana?", pelanggan boleh balas `seafood` atau `level 2` tanpa mengulang pertanyaan.
2. **Kalimat bervariasi** — tiap pesan punya beberapa varian (`messages` di `data/orders.json` bisa berupa daftar), dan varian yang sama tidak pernah dipakai dua kali berturut-turut.
3. **Rincian tidak diulang terus** — struk lengkap hanya muncul saat item pertama, saat minta total, dan saat konfirmasi. Penambahan berikutnya cukup 1–2 baris.
4. **Basa-basi tidak dihitung salah** — "halo", "makasih", "terima kasih banyak" dilayani sapaan biasa tanpa mengganggu pesanan.
5. **Sufiks `-nya` dikuasai** — "es tehnya", "bobanya", "seblaknya" tetap dikenali.

**Cara mengganti menu/cara pelanggan menyebut menu:**

Edit `data/prices.json`, tambahkan field `alias` pada item:

```json
{
  "name": "Seblak Seafood",
  "price": 25000,
  "alias": ["seafood", "seblak udang", "seblak cumi", "seblak kerang"]
}
```

Field `kata_umum` di berkas yang sama dipakai untuk memicu bot bertanya balik ketika pelanggan menyebut menu yang ambigu (mis. "seblak", "kopi", "teh").

**Cara mengganti kalimat bot & tuning:** edit `data/orders.json` (`messages`, `words`, `quick_replies`, `tuning`) — tanpa menyentuh kode.

Bila ingin bot terdengar lebih hidup, tambahkan beberapa varian untuk satu pesan (formatnya **daftar**):

```json
"added": [
  "Siap, Kak! {ringkas} Total {total}. Sudah benar?",
  "Oke, sudah masuk ya Kak {ringkas} Total {total}. Betul begitu?",
  "Noted Kak! {ringkas} Total {total}. Mau tambah lagi?"
]
```

Varian dipilih acak, dan tidak pernah sama dua kali berturut-turut.

Kata kunci perilaku pelanggan semuanya ada di `data/orders.json` → `words`:
`confirm`, `cancel`, `remove`, `soft_cancel`, `paid`, `revise`, `reference`, `chitchat`, `quantity_fillers`, `quantity`, `quantity_units`.

**Uji & verifikasi:**

```bash
python tools/test_order.py    # 158 uji + simulasi percakapan panjang
python tools/check_live.py    # 55 pesan lewat HTTP sungguhan
python tools/check_rag.py     # cek cakupan, presisi RAG, harga, & anti-karang menu
```

Ketiganya otomatis memeriksa: tidak ada balasan kosong, tidak ada kalimat identik dua kali berturut-turut, dan total selalu cocok dengan `data/prices.json`.

### 5. **Aturan Satu Sumber Harga (penting)**

Harga hanya boleh ditulis di **`data/prices.json`**. Dokumen di `rag/` **sengaja tidak memuat angka harga** — supaya tidak ada dua sumber yang bisa berbeda.

- `rag/*.md` → hanya pengetahuan non-harga: fasilitas, jam, kebijakan, isi menu, level pedas
- `data/prices.json` → satu-satunya tempat angka rupiah
- `qa.json` → memakai placeholder `{harga:seblak}`, `{harga:semua}`, dst.
- `rag_engine.answer_local()` → otomatis menambahkan tabel harga bila jawaban belum memuat angka (`store.answer_with_prices`)

**Dampak:** kalau harga berubah, cukup edit `data/prices.json`. Struk, jawaban harga per menu, dan jawaban daftar harga semuanya ikut benar — hanya satu sumber yang diedit.

Untuk memastikannya, jalankan `python tools/check_rag.py`. Alat ini gagal (exit != 0) bila dokumen RAG memuat angka harga, atau ada pertanyaan yang mengembalikan topik yang salah.

### 6. **Aturan Anti-Karang Menu (penting)**

`data/prices.json` adalah **satu-satunya sumber kebenaran menu**. Bot tidak pernah mengarang nama menu maupun menjawab harga dengan perkiraan — karena memang tidak ada model yang menimbang: jawabannya deterministik dari data.

Prinsipnya sederhana: **bot hanya boleh bicara dari data**, bukan karangan.

| Lapis | Letak | Tugas |
|---|---|---|
| 1. Penjaga katalog | `order_store.handle()` | Pelanggan menyebut nama menu yang tidak ada (untuk pesan, tanya ketersediaan, **atau tanya harga**) → jawab "belum ada di menu" |
| 2. Sumber jawaban tunggal | `rag/*.md` + `data/qa.json` + `data/prices.json` | Semua jawaban diambil dari berkas data; yang tidak ada di data → dijawab "tidak ada di data resmi" (bukan dikarang) |
| 3. Determinisme penuh | `order_store.handle()` | Harga, daftar isi kategori, dan "sudah bayar" tanpa pesanan aktif dijawab langsung dari `prices.json`/kata baku |

> Bekas fitur AI punya dua lapis tambahan (saringan `sanitize_ai_reply` dan
> aturan prompt anti-karang). `sanitize_ai_reply` masih ada di `order_store.py`
> dan diuji `tools/test_order.py`, tetapi sudah tidak dipanggil — tidak
> berbahaya, dan berguna bila AI dinyalakan lagi someday.

Contoh perilaku:

```
Anda   : saya mau pesan es kelapa muda
Bot    : Maaf Kak, *kelapa muda* belum ada di menu kami 🙏 Yang tersedia:
         Seblak, Menu Korea, Minuman Dingin, Kopi, Paket Hemat & Combo.
         Mau saya pilihkan yang paling mirip? Kalau ternyata ada di kasir,
         silakan tanya ke kasir ya, Kak.

Anda   : berapa harga gado-gado
Bot    : (sama seperti di atas — bukan "Rp10rb–25rb" seperti dulu)

Anda   : harga seblak seafood
Bot    : Seblak Seafood harganya Rp 25rb per porsi, Kak 😊   ← dari prices.json
```

Kata kunci yang dipakai deteksi ada di `data/orders.json` → `words`:
`availability`, `price_ask`, `order_verb`, `non_menu` (fasilitas/pembayaran),
`non_item` (kata umum: "harga", "level", "pedas"), `generic`, `interrogative`, `question`.

Sifat word list sengaja **konservatif**: pesan yang tidak yakin sebagai
nama menu lebih baik diteruskan ke mesin jawaban (qa.json / RAG) daripada
salah ditolak.

**Pesanan campuran** (`mau 1 seblak seafood sama gado-2`): item yang sah
tetap dicatat, dan bagian yang tidak dikenal disebutkan apa adanya — tidak
pernah dikarang menjadi menu.

### 7. **Cara menambah pengetahuan RAG**

Tulis di `rag/seblak-sultan.md` dengan pola **satu topik per paragraf**:

```markdown
## Toilet di mana?
Toilet berada di sisi kanan ruang makan, tepat setelah kasir.
```

Aturan praktis agar pencarian tetap tepat:
- **Tulis pertanyaan sebagai judul** (`## Toilet di mana?`) supaya cocok dengan cara pelanggan bertanya
- **Jangan pisahkan judul dan isi dengan baris kosong** — kalau dipisah, judulnya jadi potongan sendiri dan bisa muncul sebagai jawaban kosong
- **Satu paragraf satu topik**, maksimal ±400 karakter
- **Jangan tulis angka harga** (sumber tunggalnya `prices.json`)

**Catatan:** keranjang pesanan disimpan di memori server per sesi browser (TTL 2 jam, diatur di `data/orders.json` → `tuning.cart_ttl_seconds`). Keranjang hilang saat server di-restart, dan tidak ada data pribadi yang ditulis ke disk.

### 7. **Panel Admin**
Akses di `http://localhost:5000/admin`

**Password default:** `admin123` (segera ubah!)

**Tab RAG:**
- Upload file pengetahuan (txt, md, pdf, docx)
- Daftar file yang dimuat
- Hapus file
- Status jumlah chunk per file

**Tab Akun:**
- Ubah password admin

### 8. **Riwayat Percakapan Persisten (Konteks Chat)**
Chatbot **mengingat percakapan sebelumnya** dalam satu sesi:

- Riwayat disimpan server per sesi di `data/chats/<chat_id>.json` (bukan cuma memori browser) — **refresh halaman, buka tab baru, atau restart server** percakapan tampil kembali.
- Cookie sesi pelanggan bertahan 30 hari dan secret key disimpan di `config.json`, jadi sesi tidak hangus saat server dimatikan.
- Riwayat otomatis dibersihkan setelah `chat_history_ttl_hours` (default 24 jam), maksimal `chat_history_max_messages` pesan per sesi.
- Frontend memulihkan riwayat saat halaman dimuat lewat `GET /api/chat/history`.

**Kapan sesi dianggap baru:**

| Pemicu | Perilaku |
|---|---|
| Pesanan selesai (`sudah bayar` → terimakasih) | Sesi ditandai tertutup; pesan berikutnya langsung mulai bersih (riwayat + keranjang) |
| Menganggur > `session_idle_minutes` (default 20) | Pengunjung berikutnya dianggap sesi baru |
| Tombol **Chat Baru** di header | Reset manual seketika (`POST /api/chat/clear`) |

Jawaban fasilitas (musholla, parkir, toilet, WiFi, dll.) tidak bergantung pada
memori sesi — semuanya dibaca ulang dari `rag/` & `data/`, jadi sesi baru pun
tetap bisa menjawabnya dengan benar.

## 🔧 Konfigurasi

Chatbot berjalan penuh lokal — tidak ada provider/API key yang perlu diatur.
Yang bisa kamu sesuaikan semuanya berkas data:

| Berkas | Isi |
|---|---|
| `rag/*.md` | Tanya-jawab pengetahuan (seksi `## Pertanyaan?`) — sumber utama jawaban |
| `data/qa.json` | Intent Q&A dengan bobot kata kunci |
| `data/prices.json` | DAFTAR HARGA resmi (sumber tunggal Rupiah) |
| `data/orders.json` | Kalimat & tuning mesin pesanan |
| `data/greetings.json` | Sapaan → balasan |
| `data/engine.json` | Angka tuning (top_k, min_score, dsb) |
| `config.json` | Password admin, secret key, `order_enabled` |

Setelah menambah/mengubah dokumen RAG: lewat panel admin (upload/hapus file
memicu rebuild), atau restart server. Perubahan manual di `rag/` butuh
`python app.py` ulang.

## 📁 Struktur Folder

```
Chatbot-tugas/
├── app.py                 # Server Flask utama
├── rag_engine.py          # RAG: parse file, chunking, TF-IDF
├── order_store.py         # Mesin pemesanan: keranjang, total, konfirmasi OK/Baik
├── chat_store.py          # Riwayat percakapan per sesi (data/chats/)
├── config.json            # Pengaturan (dibuat otomatis)
├── requirements.txt       # Dependencies Python
├── data/                  # SEMUA bahasa & tuning (terpisah dari kode)
│   ├── stopwords.txt      # Stopwords ID+EN (1 kata/baris, '#' = komentar)
│   ├── greetings.json     # Pola & respons salam pembuka
│   ├── qa.json            # Dataset Q&A Seblak Sultan (keyword -> jawaban)
│   ├── responses.json     # Kalimat fallback & pesan error (user/admin)
│   ├── ui.json            # Teks UI frontend (placeholder, error client)
│   ├── orders.json        # Kalimat & tuning fitur pemesanan (order_store.py)
│   ├── prices.json        # Daftar harga resmi + alias menu (sumber tunggal)
│   └── engine.json        # Angka tuning mesin (chunk, top_k, min_score...)
├── data_store.py          # Satu-satunya jembatan kode -> data/
├── _removed-ai/           # Arsip fitur AI lama (buang saja bila yakin)
├── tools/
│   ├── update_stopwords.py  # Unduh stopwords dari GitHub (stopwords-iso)
│   ├── test_order.py        # Uji mesin pesanan + simulasi percakapan
│   ├── check_live.py        # Verifikasi 55 pesan lewat HTTP sungguhan
│   └── check_rag.py         # Cek cakupan, presisi RAG, harga, & anti-karang menu
├── rag/                   # Folder file pengetahuan (TANPA angka harga)
│   └── seblak-sultan.md   # Fasilitas, jam, kebijakan, isi menu Seblak Sultan
├── static/
│   ├── js/
│   │   ├── chat.js        # Logika frontend chat
│   │   └── admin.js       # Logika panel admin
│   └── css/
│       ├── base.css       # Layout dasar
│       ├── pedas.css      # Tema Pedas (bawaan)
│       ├── manis.css      # Tema Manis
│       └── segar.css      # Tema Segar
└── templates/
    ├── index.html         # Halaman chat
    └── admin.html         # Panel admin
```

## ❓ FAQ

**Q: Chatbot tidak merespons / stuck di "sedang mengetik"?**

A: Buka Console browser (F12) untuk lihat error. Biasanya masalahnya:
- Server Flask tidak berjalan → Jalankan `python app.py`
- Membuka file HTML langsung dari disk → Buka lewat `http://localhost:5000`
- Error CORS → Pastikan buka lewat `http://localhost:5000`, bukan `file:///`

**Q: Apakah chatbot butuh internet?**

A: Tergantung mode:
- **AI mati (RAG saja)**: Tidak butuh internet sama sekali
- **AI aktif dengan Ollama lokal**: Tidak butuh internet
- **AI aktif dengan provider cloud**: Butuh internet

**Q: Bagaimana cara menambah pengetahuan chatbot?**

A: Upload dokumen baru melalui panel admin (`http://localhost:5000/admin`) di tab RAG. Format yang didukung: txt, md, pdf, docx.

**Q: Bagaimana chatbot bisa mengingat pesanan pelanggan?**

A: Mesin pemesanan (`order_store.py`) menyimpan keranjang per sesi browser di memori server, dengan ID sesi anonim di cookie. Setiap kali pelanggan menyebut menu, pesanan ditambahkan dan chatbot mengulangi seluruh pesanan beserta totalnya, lalu menunggu konfirmasi **OK** atau **Baik**. Keranjang bertahan 2 jam (bisa diubah di `data/orders.json` → `tuning.cart_ttl_seconds`) dan hilang saat server di-restart.

**Q: Kenapa total harga dihitung Python, bukan oleh AI?**

A: Supaya angkanya pasti benar. AI (apalagi model kecil) bisa saja salah menghitung atau mengubah angka. Karena itu total selalu dihitung dari `data/prices.json` oleh Python, dan AI hanya diberi ringkasan yang sudah final (lihat blok `PESANAN PELANGGAN SAAT INI` di prompt) untuk dirapikan kalimatnya.

**Q: Pelanggan bilang "seblak" saja, kok bot malah tanya balik?**

A: Itu memang disengaja. Menu "seblak" punya banyak varian, jadi bot bertanya dulu mana yang dimaksud supaya tidak salah catat. Daftar kata ambigu diatur di `data/prices.json` → `kata_umum`. Kalau mau bot langsung memilih satu varian, cukup hapus entri `seblak` dari `kata_umum`.

**Q: Bagaimana kalau pelanggan ingin bayar QRIS?**

A: Saat ini chatbot mengarahkan pelanggan membayar ke kasir (tunai, kartu debit/kredit, atau QRIS di layar kasir) beserta total yang sudah pasti. Menampilkan gambar QRIS langsung di chat bisa ditambahkan kemudian dengan mengisi payload QRIS asli merchant di `data/qris.json`.

**Q: Apakah riwayat chat disimpan?**

A: Riwayat hanya disimpan di browser selama sesi berlangsung. 10 pesan terakhir dikirim sebagai konteks ke backend. Tidak ada riwayat permanen di server.

**Q: Kenapa chatbot tidak menjawab salam seperti "selamat pagi"?**

A: Sudah diperbaiki! Chatbot sekarang mengenali salam pembuka seperti:
- Selamat pagi/siang/sore/malam
- Halo, hai, hello, hi
- Assalamualaikum
- Apa kabar

Pola salam disimpan di `data/greetings.json` — ubah saja datanya tanpa menyentuh kode.

**Q: Darimana jawaban pertanyaan resto seperti "menu terlaris" atau "qode qris"?**

A: Dataset Q&A disimpan di `data/qa.json`. File ini menambah jalur jawaban yang lebih cepat dan akurat sebelum RAG search (jalur: greeting → Q&A dataset → RAG TF-IDF). Untuk memperbarui jawaban satu topik, edit saja blok intent (id, keywords, reply) di `data/qa.json` — tanpa menyentuh kode. Keyword berfungsi per skor: frase multi-kata = 3 pun, kata tunggal = 1 pun, dan intent dengan keyword lebih spesifik yang menang saat skor sama. Domain dataset adalah Rumah Makan Seblak Sultan, tapi strukturnya generik — bisa dipakai untuk resto atau bisnis lain.

**Q: Darimana stopwords diambil? Diproses di mana?**

A: Stopwords dimuat dari `data/stopwords.txt` (bahasa Indonesia + Inggris), bukan ditempel di kode. Datanya diunduh dari repositori terbuka [stopwords-iso](https://github.com/stopwords-iso) di GitHub (758 kata Indonesia + 1.298 kata Inggris). Untuk memperbarui/memperbanyak data:

```bash
python tools/update_stopwords.py
```

> Catatan: perintah ini butuh internet. Jika tidak ada akses, isi `data/stopwords.txt` manual (satu kata per baris).

**Q: Bisa pakai provider AI lain selain yang disebutkan?**

A: Bisa! Provider apa pun yang kompatibel dengan OpenAI API format (`/chat/completions`) bisa digunakan. Tinggal isi base URL dan API key-nya.

## 🛡️ Keamanan

- Password admin di-hash dengan SHA-256
- Session cookie untuk autentikasi admin
- File upload dibatasi ekstensi yang aman
- Nama file di-sanitize otomatis (menggunakan `secure_filename`)
- API key disimpan di `config.json` (jangan commit ke git!)

**Rekomendasi:**
1. Ubah password admin default `admin123` segera setelah instalasi
2. Jangan commit file `config.json` ke repository publik
3. Untuk production, gunakan WSGI server seperti gunicorn, bukan Flask dev server

## 📝 Lisensi

Project ini bebas digunakan untuk keperluan pembelajaran.

---

**Dibuat dengan ❤️ menggunakan Flask, Python, dan musik yang bagus** 🎵
