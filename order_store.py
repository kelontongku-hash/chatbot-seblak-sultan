"""Mesin pemesanan otomatis: catat pesanan, hitung total, tunggu konfirmasi.

ESENSIAL SAJA — seluruh kalimat & angka tuning dibaca dari
data/orders.json lewat store.orders, dan seluruh harga dibaca dari
data/prices.json (SATU-SATUNYA sumber Rupiah). Tidak ada string bahasa
tampil di file ini.

Alur status per sesi (state machine):
    CHATTING -> tambah item -> MENUNGGU_KONFIRMASI ("jawab OK / Baik")
             -> user konfirmasi -> DIKONFIRMASI (total + bayar ke kasir)
             -> user sebut "sudah bayar" -> SELESAI (keranjang dibersihkan)

Harga TIDAK pernah dihitung AI: total selalu dihitung Python dari
prices.json supaya model kecil tidak mungkin salah hitung.

Penggunaan:
    from order_store import order_engine
    hasil = order_engine.handle(chat_id, "mau 2 seblak seafood sama es teh manis")
    if hasil: return jsonify({"reply": hasil["reply"], **hasil["extra"]})
"""

import random
import re
import threading
import time

from data_store import store

# Status keranjang
STAGE_CHATTING = "chatting"                  # belum ada pesanan
STAGE_MENUNGGU = "menunggu_konfirmasi"       # pesanan dicatat, tunggu "OK"/"Baik"
STAGE_DIKONFIRMASI = "dikonfirmasi"          # pesanan dikunci, arahkan bayar ke kasir

# Indeks varian terakhir per kunci pesan, supaya kalimat tidak pernah
# sama dua kali berturut-turut.
_LAST_VARIANT = {}


# ---------------------------------------------------------------------------
# Normalisasi teks & deteksi jumlah
# ---------------------------------------------------------------------------

def _norm_raw(text):
    """Normalisasi dasar: huruf kecil, buang tanda baca, rapikan spasi."""
    t = (text or "").lower()
    t = re.sub(r"[^a-z0-9\s/]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_KNOWN_CACHE = {"key": None, "tokens": set()}


def _known_tokens():
    """Kosakata yang dikenal: token nama/alias menu + grup kata + satuan.

    Dipakai agar sufiks '-nya' hanya dipotong saat batang katanya memang
    dikenal ('tehnya' -> 'teh'), sehingga kata seperti 'hanya' tetap utuh.
    Hasil di-cache dan otomatis disegarkan saat data/ dimuat ulang.
    """
    key = id(store.prices) ^ id(store.orders)
    if _KNOWN_CACHE["key"] == key:
        return _KNOWN_CACHE["tokens"]
    tokens = set()
    for phrase, _ in _menu_index_phrases_snapshot():
        tokens.update(phrase.split(" "))
    tokens |= _filler_words() | _revise_words() | _reference_words()
    for unit in store.orders.get("words", {}).get("quantity_units", []):
        tokens.add(_norm_raw(unit))
    _KNOWN_CACHE["key"] = key
    _KNOWN_CACHE["tokens"] = tokens
    return tokens


_SUFFIX_WORDS = ("nya", "ku", "mu")
_JANGAN_DIPOTONG = {"hanya", "punya", "kaya", "saya", "kamu", "dia", "siapa", "apa"}


def normalize(text):
    """Huruf kecil, buang tanda baca, dan lepaskan sufiks kepemilikan.

    'es tehnya' -> 'es teh', 'bobanya' -> 'boba', sehingga pelanggan yang
    memakai bahasa sehari-hari tetap dipahami.
    """
    base = _norm_raw(text)
    if not base:
        return base
    known = _known_tokens()
    out = []
    for token in base.split(" "):
        if token not in _JANGAN_DIPOTONG and len(token) > 3:
            for suf in _SUFFIX_WORDS:
                if token.endswith(suf) and len(token) > len(suf):
                    stem = token[: -len(suf)]
                    if stem in known:
                        token = stem
                        break
        out.append(token)
    return " ".join(out)


def _words_of(text):
    return [w for w in normalize(text).split(" ") if w]


# Pola jawaban saat AI keluar dari peran: menyebut identitas lain, bukan
# jadi asisten umum / pemrogram. Semua ini dilarang, tapi model lokal
# kadang tetap mengatakannya saat konteksnya tidak relevan.
_PERSONA_LEAKS = (
    "saya adalah", "saya cuma", "asisten ai", "ai bahasa", "model bahasa",
    "bahasa pemrograman", "pemrograman", "koding", "coding", "programmer",
    "developer", "antigravity", "chatgpt", "gpt-", "openai", "gemini",
    "asisten virtual", "saya bukan", "tidak bisa membantu memesan",
    "tokopedia", "gojek", "gofood", "grabfood", "shopeefood", "delivery app",
    # Model kadang tetap jadi "asisten umum" dan meminta pelanggan
    # menyebutkan tempat yang ditanyakan -- padahal sudah jelas ini Seblak Sultan.
    "tempat atau bisnis", "bisnis apa", "nama tempat", "usaha apa",
    "dari tempat atau", "perusahaan atau layanan", "nama usaha",
    # Non-answer: model tidak tahu harus menjawab apa.
    "kurang memahami", "mohon diperjelas", "tolong diperjelas",
    "yang anda maksud", "dari apa ya", "tidak tahu lokasi",
    "pertanyaan kamu belum lengkap", "tanpa informasi lokasi",
    "saya tidak bisa memberikan lokasi", "di mana anda berada",
    "mohon sebutkan di mana", "minta informasi lokasi",
)


def _filler_words():
    """Kata sapaan/penutup yang tidak pernah jadi nama menu."""
    return {_norm_raw(w) for w in ("kak", "kakak", "bang", "gan", "saya", "aku",
                                   "dong", "deh", "sih", "donggo", "ya", "yeah")}


def _edit_distance_le1(a, b):
    """True jika beda a vs b <= 1 operasi (tukar/tambah/hapus 1 huruf)."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if abs(la - lb) > 1:
        return False
    if la == lb:
        return sum(1 for x, y in zip(a, b) if x != y) <= 1
    if la > lb:
        a, b = b, a
        la, lb = lb, la
    for i in range(lb):
        if a[:i] == b[:i] and a[i:] == b[i + 1:]:
            return True
    return False


def _quantity_map():
    """Kata bilangan -> angka, dari data/orders.json."""
    raw = store.orders.get("words", {}).get("quantity", {})
    result = {}
    for key, word in raw.items():
        try:
            result[str(word).lower()] = int(key)
        except (TypeError, ValueError):
            continue
    return result


def _split_quantity(token):
    """'2x' -> (2,'x'), '3' -> (3,''), 'dua' -> (None,'dua')."""
    m = re.match(r"^(\d+)([a-z]*)$", token)
    if m:
        return int(m.group(1)), m.group(2)
    return None, token


def _level_context_words():
    """Kata pemicu sebelum angka yang bagian dari nama menu.

    Contoh: 'level 2', 'isi 6', 'isi 8', 'lv 3'. Diambil otomatis dari
    nama/alias menu di prices.json, jadi ikut berubah saat menu diubah.
    """
    context = set()
    for phrase, _ in _menu_index_phrases_snapshot():
        tokens = phrase.split(" ")
        for index, token in enumerate(tokens):
            if token.isdigit() and index > 0:
                context.add(tokens[index - 1])
    return context


def _menu_index_phrases_snapshot():
    """Frasa menu tanpa import melingkar (dipakai _known_tokens).

    Memakai _norm_raw (bukan normalize) supaya tidak rekursi, karena
    normalize() butuh daftar frasa ini untuk mengenali batang kata.
    """
    phrases = []
    categories = store.prices.get("categories", []) if isinstance(store.prices, dict) else []
    for category in categories:
        for item in category.get("items", []):
            phrases.append((_norm_raw(item.get("name") or ""), item))
            for alias in item.get("alias", []) or []:
                phrases.append((_norm_raw(alias), item))
            base = re.sub(r"\s*\(.*?\)", "", item.get("name") or "")
            phrases.append((_norm_raw(base), item))
    return phrases


def _filler_words():
    """Kata pengisi yang dibuang tanpa mengubah makna ('ya','aja','dong')."""
    return {_norm_raw(w) for w in store.orders.get("words", {}).get("quantity_fillers", []) if w}


def _revise_words():
    """Kata yang menandakan pelanggan MENGUBAH jumlah ('eh jadi','ubah','ganti')."""
    return {_norm_raw(w) for w in store.orders.get("words", {}).get("revise", []) if w}


def _reference_words():
    """Kata rujukan ke item sebelumnya ('yang tadi', 'yang itu', 'yang pertama')."""
    return {_norm_raw(w) for w in store.orders.get("words", {}).get("reference", []) if w}


def _strip_phrases(text, phrases):
    """Buang frasa (termasuk multi-kata) dari teks yang sudah dinormalkan."""
    out = normalize(text)
    for phrase in sorted((p for p in phrases if p), key=len, reverse=True):
        out = out.replace(phrase, " ")
    return re.sub(r"\s+", " ", out).strip()


def _is_noise(text):
    """True bila teks tidak menyisakan kata bermakna (selain angka & pengisi).

    'yang tadi 2'  -> sisa '2'                 -> noise (angka saja)
    'oke yang itu' -> sisa kosong              -> noise
    'gak usah deh bobanya' -> sisa 'gak usah...' -> BUKAN noise
    """
    residual = _strip_phrases(text, _reference_words() | _revise_words())
    noise = _filler_words() | _revise_words() | _reference_words()
    for token in residual.split():
        if token.isdigit() or token in noise:
            continue
        return False
    return True


def _detect_quantity_ex(text, protected=None, default=1):
    """Deteksi jumlah. Kembalikan (jumlah, teks_sisa, jumlah_disebut_eksplisit).

    Kata pengisi ('ya','aja','dong') dibuang agar '2 ya' terbaca sebagai
    jumlah 2 dengan sisa kosong, bukan sebagai nama menu.
    """
    qty_map = _quantity_map()
    units = {u.lower() for u in store.orders.get("words", {}).get("quantity_units", [])}
    fillers = _filler_words()
    if protected is None:
        protected = _level_context_words()
    tokens = _words_of(text)

    found = None
    cleaned = []
    for index, token in enumerate(tokens):
        number_part, suffix = _split_quantity(token)
        if number_part is not None and 0 < number_part <= 99:
            # 'level 2' -> angka bagian nama menu, bukan jumlah pesanan
            prev = tokens[index - 1] if index > 0 else ""
            if prev in protected:
                cleaned.append(token)
                continue
            found = number_part
            # '3x' / '2kali' -> penanda kelipatan, bukan isi nama menu
            if suffix and suffix not in ("x", "kali", "buah", "pcs", "pc"):
                cleaned.append(suffix)
            continue
        if token in qty_map:
            found = qty_map[token]
            continue
        if token in units:
            continue
        if token in fillers:
            continue  # kata pengisi dibuang, angka tetap dipakai
        cleaned.append(token)

    if found is None:
        # "sebiji", "seporsi" -> awalan 'se' + satuan
        for token in tokens:
            for unit in units:
                if len(token) > len(unit) and token.startswith("se") and token.endswith(unit):
                    found = 1
                    break
            if found:
                break
    explicit = found is not None
    if found is None:
        found = default
    return found, " ".join(cleaned).strip(), explicit


def detect_quantity(text, protected=None, default=1):
    """Deteksi jumlah dari teks. Kembalikan (jumlah, teks_tanpa_jumlah).

    Mengenali: angka ('2', '2 porsi', '2x'), kata ('dua'), dan satuan
    ('sebiji'). Bila tidak disebut, dipakai `default`.

    Angka yang didahului kata pemicu menu ('level 2', 'isi 6', 'isi 8')
    tidak dihitung sebagai jumlah pesanan.
    """
    found, body, _explicit = _detect_quantity_ex(text, protected, default)
    return found, body


# ---------------------------------------------------------------------------
# Indeks menu dari prices.json
# ---------------------------------------------------------------------------

class _MenuIndex:
    """Peta frasa -> item menu. Dibangun ulang saat store.reload()."""

    def __init__(self):
        self.phrases = []
        self.items = []
        self.rebuild()

    def rebuild(self):
        self.phrases = []  # [(frasa, item), ...] diurut frasa terpanjang
        self.items = []
        min_len = store.orders.get("tuning", {}).get("min_alias_length", 3)
        categories = store.prices.get("categories", []) if isinstance(store.prices, dict) else []
        for category in categories:
            for item in category.get("items", []):
                name = item.get("name")
                if not name:
                    continue
                # Nama tanpa keterangan isi di dalam kurung, mis.
                # "Paket Berdua (2 Seblak ... Tteokbokki ...)" -> "Paket Berdua".
                base = re.sub(r"\s*\(.*?\)", "", name)
                entry = {
                    "name": name,
                    "price": item.get("price"),
                    "unit": item.get("unit", ""),
                    "category": category.get("name", ""),
                    # Dipakai saat pencocokan supaya kata di dalam kurung
                    # (mis. 'Tteokbokki' pada nama Paket Terlaris) tidak
                    # ikut dianggap pesanannya.
                    "short": normalize(base),
                }
                self.items.append(entry)
                keys = {normalize(name), entry["short"]}
                for alias in item.get("alias", []) or []:
                    keys.add(normalize(alias))
                for key in keys:
                    if len(key) >= min_len:
                        self.phrases.append((key, entry))
        # Frasa terpanjang lebih dulu agar "seblak level 2" menang atas "seblak"
        self.phrases.sort(key=lambda x: len(x[0]), reverse=True)

    def find(self, text):
        """Cari item yang cocok di teks. Kembalikan (item, frasa) atau (None, None)."""
        haystack = f" {normalize(text)} "
        for phrase, item in self.phrases:
            if f" {phrase} " in haystack:
                return item, phrase
        # Toleransi typo 1 huruf untuk satu kata (seblak seafod -> seafood)
        tokens = _words_of(text)
        if not tokens:
            return None, None
        for phrase, item in self.phrases:
            if " " in phrase:
                continue
            for token in tokens:
                if len(token) >= 4 and _edit_distance_le1(token, phrase):
                    return item, token
        return None, None

    def kata_umum_hit(self, text):
        """Kata umum yang ambigu ('seblak', 'kopi') -> perlu ditanya balik."""
        haystack = f" {normalize(text)} "
        entries = store.prices.get("kata_umum", []) if isinstance(store.prices, dict) else []
        best = None
        for entry in entries:
            kata = normalize(entry.get("kata", ""))
            if kata and f" {kata} " in haystack:
                if best is None or len(kata) > len(normalize(best.get("kata", ""))):
                    best = entry
        return best


# ---------------------------------------------------------------------------
# Parser pesanan
# ---------------------------------------------------------------------------

# Pemisah antar item: "2 seblak seafood + es teh", "dan", "sama", "koma", "plus"
_SPLIT_RE = re.compile(r"\s*(?:\+|,|\bdan\b|\bsama\b|\bserta\b|\bplus\b|\bama\b|\bjuga\b)\s*")


def _merge_items(items, limit):
    """Gabungkan item dengan nama sama jadi satu baris (qty ditambah)."""
    order = []
    by_name = {}
    for item in items:
        name = item["name"]
        if name in by_name:
            by_name[name]["qty"] = min(by_name[name]["qty"] + item["qty"], limit)
            continue
        clone = dict(item)
        by_name[name] = clone
        order.append(clone)
    return order


def parse_order(text, index):
    """Ubah teks bebas jadi daftar item pesanan.

    Kembalikan dict:
        items     : [{name, price, unit, qty, subtotal}]
        ambiguous : entry kata_umum yang perlu ditanya balik (atau None)
        unknown   : potongan teks yang tidak dikenali
        bare_qty  : jumlah tanpa nama menu ('2 ya' -> 2), atau None
        revise    : True bila pelanggan menandakan ubah jumlah ('eh jadi 3')
        menu      : item pertama yang disebut (untuk melacak konteks)
    """
    limit = store.orders.get("tuning", {}).get("max_items_per_line", 20)
    items = []
    ambiguous = None
    unknown = []
    bare_qty = None
    menu = None

    revise = any(
        f" {w} " in f" {normalize(text)} " for w in _revise_words()
    )

    segments = [s for s in _SPLIT_RE.split(text or "") if s.strip()]
    if not segments:
        segments = [text or ""]

    for segment in segments:
        qty, body, explicit = _detect_quantity_ex(segment)

        # COBA DULU: cocokkan seluruh segmen apa adanya ke menu.
        # Ini penting untuk nama menu yang memuat kata satuan, misalnya
        # "paket berdua" (kata 'paket' ikut terdaftar sebagai satuan).
        found, _ = index.find(normalize(segment))
        if found:
            items.append(
                {
                    "name": found["name"],
                    "short": found.get("short", ""),
                    "price": found["price"] or 0,
                    "unit": found["unit"],
                    "qty": qty if explicit else 1,
                    "explicit": explicit,
                }
            )
            if menu is None:
                menu = found["name"]
            continue

        if not body:
            # Hanya jumlah tanpa nama menu: '2 ya', '1 aja', '2 porsi'
            if explicit and bare_qty is None:
                bare_qty = qty
            continue
        found, _ = index.find(body)
        if found:
            items.append(
                {
                    "name": found["name"],
                    "short": found.get("short", ""),
                    "price": found["price"] or 0,
                    "unit": found["unit"],
                    "qty": qty,
                    "explicit": explicit,
                }
            )
            if menu is None:
                menu = found["name"]
            continue
        # Sisa teks yang isinya cuma kata 'eh jadi'/'dong' jangan dianggap salah
        if _is_noise(body):
            if explicit and bare_qty is None:
                bare_qty = qty
            continue
        umum = index.kata_umum_hit(body)
        if umum:
            if ambiguous is None:
                ambiguous = umum
            continue
        unknown.append(segment.strip())

    merged = _merge_items(items, limit)
    for item in merged:
        item["subtotal"] = (item["price"] or 0) * item["qty"]

    return {
        "items": merged,
        "ambiguous": ambiguous,
        "unknown": unknown,
        "bare_qty": bare_qty,
        "revise": revise,
        "menu": menu,
    }


# ---------------------------------------------------------------------------
# Engine keranjang per sesi
# ---------------------------------------------------------------------------

class OrderEngine:
    """Keranjang pesanan per chat_id, disimpan di memori + TTL.

    Keranjang sengaja TIDAK ditulis ke disk: cukup untuk satu perangkat
    kasir, hilang saat server restart, dan tidak menyimpan data pribadi.
    """

    def __init__(self):
        self._carts = {}
        self._lock = threading.Lock()
        self._menu = _MenuIndex()

    # -- bantu data --------------------------------------------------------
    def _tuning(self, key, default=None):
        return store.orders.get("tuning", {}).get(key, default)

    def _msg(self, key, **fmt):
        """Render kalimat dari data/orders.json.

        Bila nilainya berupa daftar (variants), varian lain dipilih acak —
        dan tidak pernah varian yang sama dua kali berturut-turut — supaya
        bot tidak mengulang kalimat identik. Polanya sama seperti
        responses.json -> refusal_variants, tapi dengan jaminan anti-ulang.
        """
        template = store.orders.get("messages", {}).get(key)
        if isinstance(template, list) and template:
            last = _LAST_VARIANT.get(key)
            index = random.randrange(len(template))
            if len(template) > 1 and index == last:
                index = (index + 1) % len(template)
            _LAST_VARIANT[key] = index
            template = template[index]
        if not template:
            return key
        try:
            return template.format(**fmt)
        except (KeyError, IndexError):
            return template

    def _quick(self, key):
        return list(store.orders.get("quick_replies", {}).get(key, []))

    def _words(self, group):
        return [normalize(w) for w in store.orders.get("words", {}).get(group, []) if w]

    def _has_word(self, text, group, exact=False):
        """True bila kata kunci grup cocok di teks (frasa utuh atau sama persis)."""
        cleaned = normalize(text)
        if not cleaned:
            return False
        haystack = f" {cleaned} "
        for word in self._words(group):
            if f" {word} " in haystack:
                return True
        if exact:
            return cleaned in set(self._words(group))
        return False

    def _only_confirm(self, text):
        """Teks isinya HANYA kata konfirmasi ('ok', 'baik').

        Dipakai agar 'ok, tambah es teh lagi' tidak salah dibaca sebagai
        sekadar konfirmasi pesanan.
        """
        cleaned = normalize(text)
        return bool(cleaned) and cleaned in set(self._words("confirm"))

    def _confirm_after_reference(self, text):
        """'oke yang itu' / 'ya udah ya' -> konfirmasi, rujukan diabaikan."""
        cleaned = normalize(text)
        for word in sorted(_reference_words(), key=len, reverse=True):
            if word:
                cleaned = cleaned.replace(word, " ")
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if not cleaned:
            return False
        return cleaned in set(self._words("confirm"))

    # -- siklus hidup keranjang -------------------------------------------
    def _ttl(self):
        try:
            return int(self._tuning("cart_ttl_seconds", 7200))
        except (TypeError, ValueError):
            return 7200

    def _get(self, chat_id):
        with self._lock:
            cart = self._carts.get(chat_id)
            if cart is None:
                return None
            if time.time() - cart["updated"] > self._ttl():
                self._carts.pop(chat_id, None)
                return None
            return cart

    def _ensure(self, chat_id):
        with self._lock:
            cart = self._carts.get(chat_id)
            if cart is None:
                cart = {
                    "items": [],
                    "stage": STAGE_CHATTING,
                    "updated": time.time(),
                    "awaiting": None,      # pertanyaan bot yang belum dijawab
                    "last_item": None,     # item terakhir yang dibicarakan
                    "table": None,         # nomor meja pelanggan
                    "order_type": None,    # dine-in / bungkus / ojol
                    "payment_reminded": False,
                    "last_reply_key": None,  # anti-ulang kalimat identik
                }
                self._carts[chat_id] = cart
            return cart

    def _touch(self, cart):
        cart["updated"] = time.time()

    def _set_awaiting(self, cart, kind, options=None, item=None):
        """Catat pertanyaan bot supaya jawaban singkat pelanggan bisa dipahami."""
        cart["awaiting"] = {"type": kind, "options": list(options or []), "item": item}

    def _clear_awaiting(self, cart):
        cart["awaiting"] = None

    def awaiting(self, chat_id):
        cart = self._get(chat_id)
        return dict(cart.get("awaiting") or {}) if cart else {}

    def table(self, chat_id):
        cart = self._get(chat_id)
        return cart.get("table") if cart else None

    def last_item(self, chat_id):
        """Nama item terakhir yang dibicarakan (untuk konteks AI)."""
        cart = self._get(chat_id)
        return cart.get("last_item") if cart else None


    def reset(self, chat_id):
        with self._lock:
            self._carts.pop(chat_id, None)

    def items(self, chat_id):
        cart = self._get(chat_id)
        return [dict(i) for i in cart["items"]] if cart else []

    def stage(self, chat_id):
        cart = self._get(chat_id)
        return cart["stage"] if cart else STAGE_CHATTING

    # -- operasi keranjang --------------------------------------------------
    def _add(self, cart, items):
        """Tambah item ke keranjang (nama sama -> qty digabung)."""
        limit = self._tuning("max_total_items", 60)
        existing = {i["name"]: i for i in cart["items"]}
        added = []
        for item in items:
            if item["name"] in existing:
                target = existing[item["name"]]
                target["qty"] = min(target["qty"] + item["qty"], limit)
                target["subtotal"] = (target["price"] or 0) * target["qty"]
                added.append(target)
            else:
                clone = dict(item)
                clone["subtotal"] = (clone["price"] or 0) * clone["qty"]
                cart["items"].append(clone)
                existing[clone["name"]] = clone
                added.append(clone)
        return added

    def _mentions(self, text, item):
        """True bila teks menyebut item ini.

        Hanya nama singkat + alias yang dicocokkan, BUKAN keterangan isi di
        dalam kurung. Jadi "kurangi 1 tteokbokki" tidak dianggap menghapus
        "Combo Terlaris (… + Tteokbokki + …)".
        """
        haystack = f" {normalize(text)} "
        for token in _words_of(item.get("short") or item["name"]):
            if len(token) >= 4 and f" {token} " in haystack:
                return True
        if f" {normalize(item.get('short') or item['name'])} " in haystack:
            return True
        for phrase, entry in self._menu.phrases:
            if entry["name"] == item["name"] and f" {phrase} " in haystack:
                return True
        return False

    def _remove(self, cart, text):
        """Hapus atau kurangi item. Kembalikan daftar item yang terpengaruh.

        Aturan:
          - "hapus seafood"        -> seluruh baris dihapus (default 0)
          - "hapus 1 seafood"      -> qty dikurangi 1
          - "kurangi 2 tteokbokki" -> qty dikurangi 2
        """
        affected = []
        remaining = []
        # default=0 -> tanpa jumlah eksplisit berarti hapus seluruh baris
        reduce_qty, _ = detect_quantity(text, default=0)
        for item in cart["items"]:
            if not self._mentions(text, item):
                remaining.append(item)
                continue
            if 0 < reduce_qty < item["qty"]:
                item["qty"] -= reduce_qty
                item["subtotal"] = (item["price"] or 0) * item["qty"]
                affected.append(dict(item))
                remaining.append(item)
            else:
                affected.append(dict(item))
        cart["items"] = remaining
        return affected

    # -- sesuaikan jumlah & rujukan item ------------------------------------
    def _target_item(self, cart):
        """Item yang paling mungkin dimaksud pelanggan saat menyebut jumlah saja."""
        awaiting = cart.get("awaiting") or {}
        if awaiting.get("item"):
            for item in cart["items"]:
                if item["name"] == awaiting["item"]:
                    return item
        last = cart.get("last_item")
        if last:
            for item in cart["items"]:
                if item["name"] == last:
                    return item
        if len(cart["items"]) == 1:
            return cart["items"][0]
        return None

    def _set_qty(self, cart, item, qty):
        """Set jumlah mutlak sebuah item ('eh jadi 3' -> 3 porsi)."""
        limit = self._tuning("max_total_items", 60)
        item["qty"] = max(1, min(int(qty), limit))
        item["subtotal"] = (item["price"] or 0) * item["qty"]
        return item

    def _mentions_reference(self, message):
        """True bila pelanggan merujuk item sebelumnya ('yang tadi', 'yang itu')."""
        cleaned = normalize(message)
        haystack = f" {cleaned} "
        for word in _reference_words():
            if word and f" {word} " in haystack:
                return True
        return False

    # -- perhitungan & render ----------------------------------------------
    def total(self, items):
        return sum((i.get("subtotal") or 0) for i in (items or []))

    def total_text(self, items):
        """Total dalam Rupiah. Keranjang kosong -> label netral, bukan 'Gratis'."""
        if not items:
            return self._msg("no_total")
        return store.format_price(self.total(items))

    def render_lines(self, items):
        """Baris rincian pesanan: nama, qty, harga satuan, subtotal."""
        lines = []
        for item in items or []:
            unit = (item.get("unit") or "").strip()
            if item.get("price"):
                subtotal = store.format_price(item.get("subtotal") or 0)
            else:
                subtotal = store.format_price(0) + self._msg("free_item_note")
            lines.append(
                self._msg(
                    "line_item" if unit else "line_item_nounit",
                    nama=item.get("name", ""),
                    qty=item.get("qty", 1),
                    unit=unit,
                    harga=store.format_price(item.get("price") or 0),
                    subtotal=subtotal,
                )
            )
        return "\n".join(lines)

    def _confirm_examples(self):
        """Contoh kata konfirmasi untuk ditulis di pesan ([0]=OK, [1]=Baik)."""
        words = store.orders.get("words", {}).get("confirm", [])
        ok = next((w for w in words if normalize(w) == "ok"), words[0] if words else "")
        baik = next((w for w in words if normalize(w) == "baik"), ok)
        return ok.upper(), baik.capitalize()

    def _table_note(self, cart):
        """Baris 'Meja N' untuk struk, atau kosong bila belum disebut."""
        meja = (cart or {}).get("table")
        if not meja:
            return ""
        return "\n" + self._msg("table_line", meja=meja)

    def _format(self, key, items, cart=None, **extra):
        """Render pesan dengan {ringkas}/{total}/{ok_contoh}/{baik_contoh} siap pakai."""
        ok, baik = self._confirm_examples()
        payload = {
            "ringkas": self.render_lines(items),
            "total": self.total_text(items),
            "ok_contoh": ok,
            "baik_contoh": baik,
            "meja_note": self._table_note(cart),
        }
        payload.update(extra)
        return self._msg(key, **payload)

    # -- handler utama ------------------------------------------------------
    def handle(self, chat_id, message):
        """Proses satu pesan. Kembalikan dict balasan, atau None bila bukan urusan pesanan.

        dict: {"reply": str, "source": str, "extra": {"type", "order", "quick_replies"}}
        """
        cart = self._ensure(chat_id)
        items = [dict(i) for i in cart["items"]]
        stage = cart["stage"]

        # 1) Basa-basi murni -> biarkan greeting/AI yang menjawab ------------
        #    Keranjang tetap utuh. Dicek paling awal supaya "halo"/"makasih"
        #    di tengah pesanan tidak dianggap salah sebut menu.
        if self._is_chitchat(message):
            return None

        # 2) Batalkan pesanan ------------------------------------------------
        # Dijawab juga saat keranjang kosong, kalau tidak "batal" akan
        # nyasar ke intent komplain di qa.json.
        if self._has_word(message, "cancel"):
            if not items:
                return self._reply(self._msg("nothing_to_cancel"), "order-empty", [],
                                   quick=self._quick("after_add"))
            self.reset(chat_id)
            return self._reply(self._msg("cancelled"), "order-cancel", [])

        # 3) Pesanan sudah dikonfirmasi -> arahkan bayar (sekali saja) -------
        if stage == STAGE_DIKONFIRMASI and self._has_word(message, "paid"):
            return self._paid_flow(chat_id, cart, items)

        # 3b) "Sudah bayar" tanpa pesanan aktif -> jangan diteruskan ke AI.
        #     Dulu AI menjawab 'Halo! Saya melihat Anda bilang "sudah bayar"',
        #     yaitu keluar dari peran sebagai pelayan Seblak Sultan.
        if not items and self._has_word(message, "paid"):
            return self._reply(self._msg("no_active_order"), "order-empty", [],
                               quick=self._quick("after_add"))

        parsed = parse_order(message, self._menu)

        # 4) Nomor meja / tipe order -----------------------------------------
        table = self._table_from(message, cart)
        if table:
            cart["table"] = table
            self._touch(cart)
            return self._reply(
                self._format("table_saved", items, meja=table),
                "order-table",
                items,
                quick=self._quick("after_add"),
                chat_id=chat_id,
            )

        # 5) Hapus / kurangi item --------------------------------------------
        # DICEK SEBELUM TAMBAH: "hapus seafood" menyebut nama menu.
        # Termasuk pembatalan lunak: "gak usah deh bobanya".
        if items and (self._has_word(message, "remove") or self._soft_cancel(message)):
            return self._remove_flow(chat_id, items, message)

        # 6) Lihat total ------------------------------------------------------
        # DICEK SEBELUM TAMBAH: "berapa harga seblak seafood" bukan pesanan.
        if items and self._is_total_request(message):
            return self._reply(
                self._format("total_only", items), "order-total", items,
                quick=self._quick("after_add"), chat_id=chat_id,
            )

        # 6a) Tanya harga item -> jawab dari prices.json ---------------------
        #      Harga tidak boleh dikarang/diperkirakan AI.
        harga = self._price_answer(message)
        if harga:
            return self._reply(harga, "price-item", items,
                               quick=self._quick("after_add"))

        # 6b) Minta daftar isi sebuah kategori -> jawab dari prices.json ----
        #      Jangan bawa ke AI: model pernah membalas 'menu Korea' dengan
        #      makanan Korea generik yang bukan menu kita.
        if self._is_catalog_listing(message):
            cat = self._match_category(message)
            return self._reply(
                self._msg("catalog_list",
                          nama=cat.get("name", ""),
                          daftar=store.price_table(cat.get("id"))),
                "catalog-list",
                items,
                quick=self._quick("after_add"),
            )

        # 6c) PENJAGA KATALOG ------------------------------------------------
        #      Pelanggan menyebut nama menu yang tidak ada di prices.json
        #      (dipakai untuk pesan, tanya ketersediaan, ATAU tanya harga).
        #      Harus SEBELUM langkah 7, karena pertanyaan harga langsung
        #      dialihkan ke AI dan akan meloloskan guard yang ada di bawah.
        #      Kalau pesan ini juga berisi menu sah, biarkan langkah 9 yang
        #      mencatatnya -- Jalur itu sudah melaporkan bagian tak dikenal.
        if parsed["unknown"] and not items and not parsed["items"]:
            guess = self._item_guess(message, parsed)
            if guess:
                return self._reply(
                    self._item_not_available_reply(message, guess),
                    "order-unknown-item",
                    items,
                    quick=self._quick("after_add"),
                )

        # 7) Pertanyaan menu/harga -> biar qa.json / RAG yang jawab -----------
        if self._is_menu_question(message):
            return None

        # 8) Sesuaikan jumlah: "2 ya", "eh jadi 3", "yang tadi 2" -------------
        if parsed["bare_qty"] and (self._mentions_reference(message) or parsed["revise"]):
            return self._adjust_qty_flow(chat_id, cart, items, parsed["bare_qty"])

        # 9) Tambah item ke keranjang -----------------------------------------
        if parsed["items"]:
            return self._add_flow(chat_id, cart, items, parsed, message)

        # 10) Jumlah telanjang setelah bot bertanya ("berapa porsi?") --------
        if parsed["bare_qty"]:
            return self._adjust_qty_flow(chat_id, cart, items, parsed["bare_qty"])

        # 11) Lihat total saat keranjang kosong ------------------------------
        if self._is_total_request(message):
            return self._reply(self._msg("cart_empty"), "order-empty", [],
                               quick=self._quick("after_add"))

        # 12) Konfirmasi pesanan (murni kata konfirmasi) ---------------------
        if items and (self._only_confirm(message)
                      or self._confirm_after_reference(message)):
            if stage == STAGE_DIKONFIRMASI:
                return self._pay_flow(chat_id, cart, items)
            return self._confirm_flow(chat_id, items)

        # 13) Kata umum ambigu ("mau seblak") -------------------------------
        if parsed["ambiguous"]:
            entry = parsed["ambiguous"]
            self._set_awaiting(cart, "menu", item=entry.get("kata"))
            self._touch(cart)
            return self._reply(
                self._msg(
                    "ask_quantity",
                    kata=entry.get("kata", ""),
                    pilihan=entry.get("pilihan", ""),
                ),
                "order-ask",
                items,
            )

        # 14) Konfirmasi tanpa keranjang ------------------------------------
        # "ok"/"baik" saat belum ada pesanan: jangan diteruskan ke AI (AI
        # menolaknya karena tak ada di data). Arahkan ke menu.
        if not items and self._only_confirm(message):
            return self._reply(
                self._msg("cart_empty_confirm"), "order-empty", [],
                quick=self._quick("after_add"),
            )

        # 15b) Ingin menambah/memesan lagi tanpa menyebut menu ----------------
        #      "mau pesan lagi", "mau order lagi", "tambah dong" — dulu
        #      nyasar ke greeting ("mau pesan" -> tawaran lihat menu) atau
        #      ke AI yang menolak karena pesanan sudah dikonfirmasi.
        #      Hanya jika masih ada keranjang; tanpa keranjang, tawaran
        #      menu dari greeting memang yang dimaksud. Sisa kata dihitung
        #      supaya pertanyaan sungguhan ("mau tanya, plastiknya gak?")
        #      tetap dilayani AI, bukan dicap sebagai permintaan menambah.
        #      (parsed["unknown"] sengaja tidak dicek: parser memasukkan
        #      seluruh frasa ke unknown padahal isinya murni kata bantu.)
        #      Dicek SEBELUM langkah 15 agar di tahap menunggu-konfirmasi
        #      pun jawabannya "mau tambah apa", bukan "belum nangkep".
        if items and self._has_word(message, "order_verb"):
            sisa, _ = self._residual_words(message, self._matched_words(parsed))
            if not sisa:
                return self._reply(
                    self._msg("ask_add_more"),
                    "order-ask",
                    items,
                    quick=self._quick("after_add"),
                    chat_id=chat_id,
                )

        # 15) Teks tak dikenali saat pesanan menunggu konfirmasi ---------------
        #     Hanya di tahap ini, supaya keluhan/pertanyaan lain setelah
        #     pesanan dikunci tetap dilayani greeting/AI seperti biasa.
        if parsed["unknown"] and items and stage == STAGE_MENUNGGU:
            return self._reply(
                self._format("not_found_soft", items,
                             kata=", ".join(parsed["unknown"])),
                "order",
                items,
                quick=self._quick("after_add"),
            )

        return None

    # ------------------------------------------------------------------
    # LAPIS 1 - Penjaga katalog: pelanggan mau pesan / menanyakan menu yang
    # tidak ada di data/prices.json. Dijawab deterministik, tanpa panggil AI.
    # ------------------------------------------------------------------
    def _menu_options(self):
        """Nama kategori menu resmi, ditawarkan sebagai alternatif."""
        cats = (store.prices or {}).get("categories", [])
        seen, out = set(), []
        for cat in cats:
            name = (cat.get("name") or "").strip()
            if name and name.lower() not in seen:
                seen.add(name.lower())
                out.append(name)
        return ", ".join(out) if out else "silakan tanya kasir"

    def _residual_words(self, message, drop=()):
        """Kata sisa setelah dibuang kata order, kata tanya, dan item yang sudah cocok.

        `drop` berisi kata dari item yang SUDAH dikenali. Jangan membuang
        seluruh kosakata menu: 'nasi goreng' bukan menu kita, padahal kata
        'goreng' muncul di 'Mandu Goreng'.
        """
        noise = (set(self._words("order_intent"))
                 | set(self._words("availability"))
                 | set(self._words("question"))
                 | set(self._words("quantity_units"))
                 | set(self._words("non_menu"))
                 | set(self._words("generic"))
                 | set(self._words("non_item"))
                 | set(self._words("price_ask"))
                 | set(drop)
                 | _reference_words()
                 | _filler_words())
        sisa, jumlah = [], {}
        for token in _words_of(message):
            if token in noise or token in store.stopwords or token.isdigit():
                continue
            sisa.append(token)
            jumlah[token] = jumlah.get(token, 0) + 1
        return sisa, jumlah

    @staticmethod
    def _looks_like_item(sisa, jumlah):
        """Apakah sisa kata ini terlihat seperti nama menu?"""
        if not sisa:
            return None
        unik = list(dict.fromkeys(sisa))
        # Mirip nama menu: >=2 kata unik, ATAU 1 kata panjang ('kelapa'),
        # ATAU kata yang diulang ('gado gado').
        if len(unik) >= 2 or any(len(w) >= 5 for w in unik) \
                or any(v >= 2 for v in jumlah.values()):
            return " ".join(unik)
        return unik[0] if len(unik[0]) >= 4 else None

    @staticmethod
    def _matched_words(parsed):
        """Kata dari item yang sudah dikenali, untuk dibuang dari tebakan."""
        words = set()
        for item in ((parsed or {}).get("items") or []):
            words.update(_words_of(item.get("name") or ""))
        return words

    def _item_guess(self, message, parsed=None):
        """Nama menu yang dicoba pelanggan tapi tidak ada di katalog.

        Returns None (jadi tidak diblokir) bila pelanggan tidak jelas berniat
        memesan/menanyakan ketersediaan/harga, atau sisa kalimatnya memang
        bukan nama menu -- misalnya 'mau pesan 2 porsi' atau 'apa yang enak'.
        """
        if not (self._has_word(message, "order_intent")
                or self._has_word(message, "availability")
                or self._has_word(message, "price_ask")):
            return None
        sisa, jumlah = self._residual_words(message, self._matched_words(parsed))
        if not sisa:
            return None
        unik = list(dict.fromkeys(sisa))
        # Dua kata unik ATAU kata berulang = indikasi kuat nama menu, walau
        # kalimatnya interrogatif ('berapa harga gado-gado').
        if len(unik) >= 2 or any(v >= 2 for v in jumlah.values()):
            return " ".join(unik)
        # Cuma satu kata: kalau kalimatnya tanya, itu pertanyaan umum
        # ('apa yang enak', 'level pedasnya berapa') -- bukan menu bernama.
        if self._has_word(message, "interrogative"):
            return None
        if len(sisa[0]) >= 5:
            return sisa[0]
        # Kata tunggal pendek ('sate', 'pizza') tetap dianggap menu kalau
        # pelanggan memakai verba order ('mau pesan sate') atau menanyakan
        # harganya ('harga sate') -- dua-duanya atas nama menu tertentu.
        if (self._has_word(message, "order_verb")
                or self._has_word(message, "price_ask")) and len(sisa[0]) >= 4:
            return sisa[0]
        return None

    def _unknown_item_label(self, unknown_list, parsed=None):
        """Nama yang tidak ketemu dari segmen tak dikenal (pesan campuran)."""
        sisa, jumlah = self._residual_words(" ".join(unknown_list or []),
                                            self._matched_words(parsed))
        return self._looks_like_item(sisa, jumlah)

    def _item_not_available_reply(self, message, nama):
        return self._format("item_not_available", [],
                            nama=nama, opsi=self._menu_options())

    # ------------------------------------------------------------------
    # LAPIS 2 - Validasi jawaban AI: karangan menu + kebocoran persona.
    # Pengaman kedua, untuk kasus yang lolos dari penjaga di atas.
    # ------------------------------------------------------------------
    def _persona_leak(self, reply):
        low = (reply or "").lower()
        return any(mark in low for mark in _PERSONA_LEAKS)

    def _hallucinated_menu(self, reply, message):
        """Nama menu fiktif yang dipakai AI padahal tidak ada di katalog.

        Hanya memeriksa kata yang _item_guess() sudah yakini sebagai
        nama menu -- supaya kata umum ('harga', 'menu') tidak salah tertangkap.
        """
        if not reply:
            return None
        nama = self._item_guess(message, parse_order(message, self._menu))
        if not nama:
            return None
        low = reply.lower()
        for word in _words_of(nama):
            if len(word) >= 3 and word in low:
                return word
        return None

    def sanitize_ai_reply(self, reply, message=""):
        """Kembalikan (balasan_aman, alasan) bila jawaban AI tidak dipercaya."""
        if self._persona_leak(reply):
            return self._msg("persona_anchor"), "persona-leak"
        karangan = self._hallucinated_menu(reply, message)
        if karangan:
            return self._item_not_available_reply(message, karangan), "hallucinated-menu"
        return reply, None

    def _is_chitchat(self, message):
        """True bila pesan hanya basa-basi (halo, makasih, sapaan)."""
        residual = _strip_phrases(
            message, set(self._words("chitchat")) | _reference_words()
        )
        return not residual.strip()

    def _soft_cancel(self, message):
        """Pembatalan lunak: 'gak usah deh bobanya' -> hapus item yang disebut."""
        cleaned = f" {normalize(message)} "
        group = store.orders.get("words", {}).get("soft_cancel", [])
        return any(f" {normalize(w)} " in cleaned for w in group if w)

    def _table_from(self, message, cart):
        """Ambil nomor meja bila bot menanyakannya atau tamu menyebut meja.

        Mengenali: 'meja 4', 'nomor 7', '4', 'saya di meja 12'.
        """
        cleaned = normalize(message)
        if not cleaned:
            return None
        awaiting = (cart.get("awaiting") or {}).get("type")
        has_kata = "meja" in cleaned
        if not has_kata and awaiting != "table":
            return None
        match = re.search(r"(\d{1,3})", cleaned)
        if not match:
            if has_kata:
                self._set_awaiting(cart, "table")
            return None
        return match.group(1)

    def _adjust_qty_flow(self, chat_id, cart, items, qty):
        """Ubah jumlah item yang sedang dibicarakan ('eh jadi 3', '2 ya')."""
        target = self._target_item(cart)
        if target is None:
            if not items:
                return self._reply(
                    self._msg("cart_empty_confirm"), "order-empty", [],
                    quick=self._quick("after_add"),
                )
            return self._reply(
                self._format("ask_which_item", items, jumlah=qty),
                "order-ask",
                items,
                quick=self._quick("after_add"),
            )
        old_qty = target["qty"]
        self._set_qty(cart, target, qty)
        self._touch(cart)
        cart["stage"] = STAGE_MENUNGGU
        cart["last_item"] = target["name"]
        self._clear_awaiting(cart)
        all_items = [dict(i) for i in cart["items"]]
        # Jumlahnya memang sudah begitu -> jangan tytułin "diubah".
        key = "qty_same" if target["qty"] == old_qty else "qty_changed"
        return self._reply(
            self._format(key, all_items, nama=target["name"], qty=target["qty"]),
            "order-qty",
            all_items,
            quick=self._quick("after_add"),
            chat_id=chat_id,
        )

    def _paid_flow(self, chat_id, cart, items):
        """Pelanggan bilang sudah bayar -> terima sekali, lalu variasi singkat."""
        if cart.get("payment_reminded"):
            reply = self._format("thanks_done", items)
            self.reset(chat_id)
            return self._reply(reply, "order-done", [])
        cart["payment_reminded"] = True
        self._touch(cart)
        return self._reply(
            self._format("confirm_again", items, cart=cart), "order-paid", items,
            quick=self._quick("after_confirm"), chat_id=chat_id,
        )

    def _pay_flow(self, chat_id, cart, items):
        """Sudah dikonfirmasi, pelanggan menyahut lagi -> variasi, bukan ulang."""
        if cart.get("payment_reminded"):
            self.reset(chat_id)
            return self._reply(self._format("thanks_done", items), "order-done", [])
        cart["payment_reminded"] = True
        self._touch(cart)
        return self._reply(
            self._format("pay_to_cashier", items, cart=cart), "order-pay", items,
            quick=self._quick("after_confirm"), chat_id=chat_id,
        )


    def _is_total_request(self, message):
        """Deteksi permintaan lihat total ('berapa totalnya', 'cek tagihan')."""
        cleaned = normalize(message)
        if not cleaned:
            return False
        if any(k in cleaned for k in ("total", "tagihan", "hitung", "jumlah")):
            return True
        return "berapa" in cleaned and ("bayar" in cleaned or "harga" in cleaned)

    def _is_menu_question(self, message):
        """True bila user sedang BERTANYA menu/harga, bukan memesan.

        Contoh: "berapa harga seblak seafood", "harga kopi berapa",
        "menu seblak ada apa aja". Pesan seperti ini harus dilayani
        qa.json/RAG, bukan dicatat sebagai pesanan.
        """
        cleaned = normalize(message)
        if not cleaned:
            return False
        # "berapa totalnya"/"cek tagihan" urusannya keranjang, bukan menu
        if any(k in cleaned for k in ("total", "tagihan", "hitung")):
            return False
        asks_price = any(k in cleaned for k in ("harga", "harganya", "berapa"))
        asks_info = any(
            k in cleaned
            for k in ("menu", "daftar", "rekomendasi", "pilihan", "varian",
                      "apa aja", "apa saja", "ada apa", "lihat", "tampilkan")
        )
        # Kata ajakan memesan membatalkan anggapan "cuma bertanya"
        intent = any(
            f" {w} " in f" {cleaned} "
            for w in self._words("order_intent")
        )
        if intent and any(k in cleaned for k in ("mau pesan", "pesan", "beli")):
            # "mau pesan seblak seafood" -> tetap pesanan
            if not asks_info and not cleaned.startswith("berapa"):
                return False
        if asks_price and not intent:
            return True
        if asks_info and ("harga" in cleaned or "menu" in cleaned):
            return True
        # "kopi apa saja?", "teh apa aja?" -> pertanyaan daftar, bukan
        # pesanan. Tanpa kata memesan & tanpa jumlah eksplisit, engine
        # dulu mencatat "kopi apa saja" sebagai 1 porsi kopi (bug:
        # keranjang terisi senyap lalu membajak pertanyaan berikutnya).
        if any(k in cleaned for k in ("apa saja", "apa aja", "apaan")):
            toks = _words_of(cleaned)
            has_verb = any(
                f" {w} " in f" {cleaned} " for w in self._words("order_verb")
            )
            qty_words = set(
                str(w).lower()
                for w in (store.orders.get("words", {}).get("quantity", {}) or {}).values()
            )
            has_qty = any(t.isdigit() for t in toks) or any(t in qty_words for t in toks)
            if not has_verb and not has_qty:
                return True
        return False

    def _match_category(self, message):
        """Kategori katalog yang disebut pelanggan, atau None."""
        cleaned = f" {normalize(message)} "
        for cat in (store.prices or {}).get("categories", []):
            nama = normalize(cat.get("name") or "")
            if nama and f" {nama} " in cleaned:
                return cat
            for alias in cat.get("keywords", []) or []:
                alias = normalize(alias)
                if alias and f" {alias} " in cleaned:
                    return cat
        return None

    def _is_catalog_listing(self, message):
        """True bila pelanggan minta melihat isi sebuah kategori menu.

        Dilayani langsung dari data/prices.json supaya tidak bergantung
        pada AI. Dulu AI sempat menjawab 'menu Korea' dengan makanan Korea
        generik (Bibimbap, Bulgogi) yang bukan menu kita.
        """
        cleaned = normalize(message)
        if not cleaned:
            return False
        if any(k in cleaned for k in ("total", "tagihan", "hitung", "harga")):
            return False
        if not any(k in cleaned for k in ("menu", "daftar", "lihat", "tampilkan",
                                          "apa aja", "apa saja", "ada apa",
                                          "pilihan", "varian", "isi")):
            return False
        if any(f" {w} " in f" {cleaned} " for w in self._words("order_intent")):
            return False
        return self._match_category(message) is not None

    def _price_answer(self, message):
        """Balasan harga resmi dari data/prices.json, atau None.

        Penting: jangan mengandalkan AI untuk harga. Dulu AI menjawab
        'harga seblak seafood' dengan perkiraan pasar umum, bukan Rp 25rb
        milik kita.
        """
        cleaned = normalize(message)
        if not any(k in cleaned for k in ("harga", "berapa", "harganya", "rate")):
            return None
        if any(k in cleaned for k in ("total", "tagihan", "semua", "list", "daftar")):
            return None
        found, _ = self._menu.find(cleaned)
        if found and found.get("price"):
            return self._msg("price_item",
                             nama=found["name"],
                             harga=store.format_price(found["price"]),
                             satuan=found.get("unit", ""))
        # Kata umum ('seblak', 'teh') -> tampilkan varian beserta harganya.
        entry = self._menu.kata_umum_hit(cleaned)
        if entry:
            return self._msg("price_variants",
                             kata=entry.get("kata", ""),
                             daftar=entry.get("pilihan", ""))
        return None

    def _add_flow(self, chat_id, cart, items, parsed, message=""):
        """Tambah item, lalu minta konfirmasi OK / Baik.

        B2: rincian penuh hanya pada item pertama; penambahan berikutnya
        cukup ringkas supaya percakapan tidak terasa seperti struk.
        """
        is_first = not cart["items"]
        pre_existing = {i["name"] for i in cart["items"]}

        # Item disebut ulang tanpa jumlah ("seafoodnya yang itu" padahal sudah
        # ada) -> JANGAN ditambah lagi, cukup pastikan sudah tercatat.
        repeats = [
            i for i in parsed["items"]
            if i["name"] in pre_existing and not i.get("explicit")
        ]
        fresh = [i for i in parsed["items"] if i not in repeats]

        if repeats and not fresh and not parsed["unknown"]:
            names = ", ".join(dict.fromkeys(i["name"] for i in repeats))
            return self._reply(
                self._format("already_have", [dict(i) for i in cart["items"]],
                             nama=names, ok_contoh=self._confirm_examples()[0]),
                "order",
                [dict(i) for i in cart["items"]],
                quick=self._quick("after_add"),
                chat_id=chat_id,
            )

        added = self._add(cart, parsed["items"])
        self._touch(cart)
        # Pesanan yang SUDAH dikonfirmasi lalu ditambah lagi -> buka ulang:
        # siklus pengingat bayar dimulai dari nol dan pelanggan diberi tahu.
        reopened = cart["stage"] == STAGE_DIKONFIRMASI
        if reopened:
            cart["payment_reminded"] = False
        cart["stage"] = STAGE_MENUNGGU
        if parsed["menu"]:
            cart["last_item"] = parsed["menu"]
        self._clear_awaiting(cart)
        all_items = [dict(i) for i in cart["items"]]

        if repeats and not parsed["unknown"]:
            # Campuran: sebagian sudah ada, sebagian benar-benar baru.
            names = ", ".join(dict.fromkeys(i["name"] for i in repeats))
            reply = self._format("already_have_note", all_items, nama=names) + "\n\n"
            reply += self._format(
                "added" if is_first else "added_short", all_items,
                item=self.render_lines(added), jumlah=len(all_items),
                ok_contoh=self._confirm_examples()[0],
                baik_contoh=self._confirm_examples()[1],
            )
            return self._reply(reply, "order-add", all_items,
                               quick=self._quick("after_add"), chat_id=chat_id)

        if parsed["unknown"]:
            # Pesanan campuran: simpan yang valid, sebut yang tidak ketemu.
            # Yang tidak dikenal TIDAK boleh dikarang jadi menu.
            menebak = self._unknown_item_label(parsed["unknown"], parsed)
            reply = self._format(
                "not_found_partial",
                all_items,
                dapat=self.render_lines(added),
                tidak=menebak or ", ".join(parsed["unknown"]),
            ) + "\n\n" + self._format(
                "added_more", all_items,
                item=self.render_lines(added),
                jumlah=len(all_items),
            )
        elif is_first:
            reply = self._format("added", all_items)
        else:
            reply = self._msg(
                "added_short",
                item=self.render_lines(added),
                total=self.total_text(all_items),
                jumlah=len(all_items),
                ok_contoh=self._confirm_examples()[0],
                baik_contoh=self._confirm_examples()[1],
            )
        if reopened:
            reply = self._msg("reopen_note") + reply
        return self._reply(reply, "order-add", all_items,
                           quick=self._quick("after_add"), chat_id=chat_id)

    def _confirm_flow(self, chat_id, items):
        """Kunci pesanan: tampilkan ringkasan rinci + total + arah bayar ke kasir."""
        cart = self._ensure(chat_id)
        cart["stage"] = STAGE_DIKONFIRMASI
        # Konfirmasi baru (mis. setelah buka ulang) = siklus pengingat baru.
        cart["payment_reminded"] = False
        cart["last_reply_key"] = "confirm"
        self._clear_awaiting(cart)
        self._touch(cart)
        return self._reply(
            self._format("confirm", items, cart=cart),
            "order-confirm",
            items,
            quick=self._quick("after_confirm"),
            chat_id=chat_id,
        )

    def _remove_flow(self, chat_id, items, message):
        """Hapus/kurangi item lalu tampilkan ringkasan terbaru."""
        cart = self._ensure(chat_id)
        affected = self._remove(cart, message)
        self._touch(cart)
        remaining = [dict(i) for i in cart["items"]]

        if not affected:
            # Ada kata "hapus"/"gak usah" tapi item yang disebut tidak ada di
            # pesanan. Sebutkan nama seperti yang pelanggan ucapkan (mis.
            # "boba"), bukan nama katalog panjang.
            found, phrase = self._menu.find(normalize(message))
            if found:
                short = found.get("short") or found["name"]
                mentioned = phrase if (phrase and len(phrase) < len(short)) else short
            else:
                umum = self._menu.kata_umum_hit(normalize(message))
                if umum:
                    mentioned = umum.get("kata", "")
                else:
                    mentioned = ", ".join(
                        w for w in _words_of(message)
                        if len(w) >= 4
                        and w not in self._words("remove")
                        and w not in self._words("soft_cancel")
                        and w not in _filler_words()
                    ) or message
            return self._reply(
                self._msg("not_in_order", kata=mentioned or message)
                + "\n\n"
                + self._format("awaiting_confirm", remaining),
                "order",
                remaining,
                quick=self._quick("after_add"),
                chat_id=chat_id,
            )
        if not remaining:
            cart["stage"] = STAGE_CHATTING
            cart["last_item"] = None
            self._clear_awaiting(cart)
            return self._reply(self._msg("removed_all"), "order-remove", [])

        cart["stage"] = STAGE_MENUNGGU
        cart["last_item"] = remaining[-1]["name"]
        self._clear_awaiting(cart)
        return self._reply(
            self._msg(
                "removed",
                item=self.render_lines(affected),
                ringkas=self.render_lines(remaining),
                total=self.total_text(remaining),
            ),
            "order-remove",
            remaining,
            quick=self._quick("after_remove"),
            chat_id=chat_id,
        )

    def _reply(self, reply, source, items, quick=None, chat_id=None, stage=None):
        """Bungkus balasan agar app.py bisa kirim langsung ke frontend."""
        if stage is None:
            stage = self.stage(chat_id) if chat_id else self.stage_of(items)
        return {
            "reply": reply,
            "source": source,
            "extra": {
                "type": "text",
                "order": {
                    "items": [
                        {
                            "name": i.get("name", ""),
                            "qty": i.get("qty", 1),
                            "price": i.get("price") or 0,
                            "subtotal": i.get("subtotal") or 0,
                            "unit": i.get("unit", ""),
                        }
                        for i in (items or [])
                    ],
                    "total": self.total(items),
                    "total_text": self.total_text(items),
                    "stage": stage,
                },
                "quick_replies": quick or [],
            },
        }

    def stage_of(self, items):
        """Status tampilan dari isi keranjang (untuk frontend)."""
        return STAGE_MENUNGGU if items else STAGE_CHATTING

    def rebuild(self):
        """Panggil usai data/prices.json atau data/orders.json diubah di admin."""
        store.reload()
        self._menu.rebuild()


order_engine = OrderEngine()
