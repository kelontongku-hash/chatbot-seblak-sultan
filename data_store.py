"""Pusat data bahasa & tuning: satu-satunya jembatan kode -> folder data/.

Mesin Python (app.py, rag_engine.py, order_store.py) dilarang menyimpan
kalimat user atau angka tuning di dalam kode. Semua dibaca dari berkas
JSON/TXT di bawah ini lewat class DataStore:

    data/engine.json     angka tuning (chunk_size, top_k, min_score, ...)
    data/responses.json  kalimat jawaban & pesan error untuk user/admin
    data/ui.json         teks UI frontend (placeholder, error client)
    data/greetings.json  sapaan -> balasan
    data/qa.json         dataset intent Q&A resto/bisnis
    data/prices.json     DAFTAR HARGA resmi (sumber tunggal Rupiah) + alias menu
    data/orders.json     kalimat & tuning fitur pemesanan (order_store.py)
    data/chats/          riwayat percakapan per sesi (chat_store.py)
    data/stopwords.txt   daftar stopword
    config.json          password admin, secret key, order_enabled

Penggunaan:
    from data_store import store
    store.get_engine("top_k", 3)
    store.responses["fallback_no_match"]
"""

import json
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(BASE_DIR, "data")

_ENCODINGS = ("utf-8", "latin-1")

# Nilai bawaan bila berkas data hilang/rusak — mesin tetap hidup.
_DEFAULT_ENGINE = {
    "chunk_size": 500,
    "top_k": 3,
    "min_score": 1.0,
    "qa_phrase_weight": 3,
    "qa_word_weight": 1,
    "greeting_max_words": 4,
    "answer_max_chars": 900,
    "answer_extra_max_chars": 300,
    "chat_history_max_messages": 50,
    "chat_history_ttl_hours": 24,
    "session_idle_minutes": 20,
}

_DEFAULT_RESPONSES = {
    "fallback_no_docs": "Maaf, belum ada dokumen pengetahuan yang dimuat.",
    "fallback_no_match": "Maaf, saya tidak menemukan informasi terkait.",
    "refusal_no_context": "Maaf, info itu tidak ada di data resmi.",
    "refusal_variants": [],
    "answer_extra_prefix": "Tambahan: ",
    "truncation_suffix": "...",
    "errors": {},
    "ai_errors": {},
}

_DEFAULT_ORDERS = {
    "description": "",
    "version": "",
    "messages": {},
    "words": {},
    "quick_replies": {},
    "tuning": {
        "max_items_per_line": 20,
        "max_total_items": 60,
        "cart_ttl_seconds": 7200,
        "min_alias_length": 3,
        "max_alias_words": 5,
    },
}

def _read_json(filename, default):
    path = os.path.join(DATA_DIR, filename)
    if not os.path.isfile(path):
        return dict(default) if isinstance(default, dict) else default
    for encoding in _ENCODINGS:
        try:
            with open(path, "r", encoding=encoding) as f:
                data = json.load(f)
            if isinstance(default, dict) and isinstance(data, dict):
                merged = dict(default)
                merged.update(data)
                return merged
            return data
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            continue
    return dict(default) if isinstance(default, dict) else default


def _read_word_set(filename):
    path = os.path.join(DATA_DIR, filename)
    if not os.path.isfile(path):
        return set()
    for encoding in _ENCODINGS:
        try:
            with open(path, "r", encoding=encoding) as f:
                lines = f.readlines()
            words = set()
            for line in lines:
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                words.update(w.lower() for w in line.split())
            if words:
                return words
        except (UnicodeDecodeError, OSError):
            continue
    return set()


class DataStore:
    """Cache memori untuk seluruh berkas data/. Panggil reload() usai edit data."""

    def __init__(self):
        self.reload()

    def reload(self):
        self.engine = _read_json("engine.json", _DEFAULT_ENGINE)
        self.responses = _read_json("responses.json", _DEFAULT_RESPONSES)
        self.responses.setdefault(
            "refusal_no_context", _DEFAULT_RESPONSES["refusal_no_context"]
        )
        self.ui = _read_json("ui.json", {"client": {}})
        self.prices = _read_json("prices.json", {"categories": []})
        self.orders = _read_json("orders.json", _DEFAULT_ORDERS)
        self.stopwords = _read_word_set("stopwords.txt")
        greetings = _read_json("greetings.json", {"phrases": [], "words": []})
        self.greeting_phrases = [
            (item.get("match", ""), item.get("reply", ""))
            for item in greetings.get("phrases", [])
            if item.get("match")
        ]
        self.greeting_words = {
            item.get("match", ""): item.get("reply", "")
            for item in greetings.get("words", [])
            if item.get("match")
        }
        qa = _read_json("qa.json", {"intents": []})
        self.qa_intents = qa.get("intents", [])

    # -- akses cepat dengan fallback -------------------------------------
    def get_engine(self, key, default=None):
        return self.engine.get(key, default)

    def format_price(self, rupiah):
        try:
            n = int(rupiah)
        except (TypeError, ValueError):
            return str(rupiah)
        if n == 0:
            return str(self.responses.get("free_word", "Gratis"))
        if n % 1000 == 0:
            return f"Rp {n // 1000}rb"
        return f"Rp {n:,}".replace(",", ".")

    def price_table(self, category_id=None):
        """Render daftar harga dari prices.json jadi teks siap tampil."""
        cats = self.prices.get("categories", [])
        if category_id:
            cats = [c for c in cats if c.get("id") == category_id]
        lines = []
        for cat in cats:
            lines.append(f"{cat.get('name', '').upper()}:")
            for item in cat.get("items", []):
                lines.append(
                    f"• {item.get('name')} — {self.format_price(item.get('price'))}"
                    + (f" ({item['desc']})" if item.get("desc") else "")
                )
        return "\n".join(lines)

    def all_prices_text(self):
        return self.price_table()

    def price_context_for(self, query):
        """Pilih tabel harga yang paling relevan dengan pertanyaan.

        Dipakai untuk menyisipkan harga ke konteks AI tanpa membuat konteks
        terlalu panjang untuk model kecil. Kalau pertanyaan bersifat umum
        ("semua harga"), seluruh kategori dikirim.

        Pencocokan memakai KATA UTUH, bukan substring: routing "es" dulu
        ikut nyangkut di "pesananku" dan menyisipkan tabel minuman ke
        jawaban komplain. Frasa multi-kata tetap dicek sebagai potongan teks.
        """
        prices = self.prices if isinstance(self.prices, dict) else {}
        text = (query or "").lower()
        tokens = set(re.findall(r"[a-z0-9']+", text))

        def _hit(word):
            if not word:
                return False
            if " " in word or "-" in word:
                return word in text
            return word in tokens

        semua = [str(k).lower() for k in (prices.get("routing_semua", []) or [])]
        if any(_hit(k) for k in semua):
            return self.price_table()

        for entry in prices.get("routing", []) or []:
            category = entry.get("kategori")
            words = [str(w).lower() for w in entry.get("kata", [])]
            if any(_hit(word) for word in words):
                table = self.price_table(category)
                if table:
                    return table
        return ""

    def answer_with_prices(self, query, answer):
        """Pastikan pertanyaan harga tetap dijawab dengan angka, tanpa AI.

        Dipakai jalur lokal (RAG) supaya knowledge base tidak perlu memuat
        harga — prices.json tetap satu-satunya sumber angka.
        """
        text = answer or ""
        if not text.strip():
            return text
        # Sudah ada angka harga di jawabannya -> tidak perlu tambahan.
        if re.search(r"\d+\s*(rb|ribu)|\d{4,}", text):
            return text
        table = self.price_context_for(query)
        if not table:
            return text
        return f"{text.rstrip()}\n\n{table}"

    def error(self, key, **fmt):
        template = self.responses.get("errors", {}).get(key, key)
        try:
            return template.format(**fmt)
        except (KeyError, IndexError):
            return template

    def refusal(self):
        """Kalimat penolakan humanis: pilih varian acak agar tidak monoton."""
        import random

        variants = self.responses.get("refusal_variants", [])
        if variants:
            return random.choice(variants)
        return self.responses.get("refusal_no_context", "")

    def ai_error(self, key, **fmt):
        template = self.responses.get("ai_errors", {}).get(key, key)
        try:
            return template.format(**fmt)
        except (KeyError, IndexError):
            return template


store = DataStore()
