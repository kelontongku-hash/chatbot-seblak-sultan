"""Pemantau data RAG: cek cakupan, presisi, dan duplikasi harga.

Dipakai sebagai gerbang sebelum commit — keluar dengan kode != 0 bila ada
yang gagal, jadi regresi RAG langsung ketahuan.

Jalankan:
    python tools/check_rag.py
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

from data_store import store  # noqa: E402
from rag_engine import RAGEngine, match_greeting, match_qa  # noqa: E402

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAG_DIR = os.path.join(BASE_DIR, "rag")

# Pola angka harga. Sengaja TIDAK menangkap angka lain seperti jam (10.00),
# level (Level 2), isi (isi 6 pcs), atau ukuran (S/M/L).
HARGA_RE = re.compile(r"Rp\s?[\d.,]+|\d+\s*ribu|\d+\s*rb\b", re.IGNORECASE)

# Pertanyaan tipikal pelanggan untuk mengukur cakupan jawaban.
PERTANYAAN = [
    "menu apa aja yang ready", "varian kuahnya apa saja",
    "kuah jeletot itu apa", "seblak keju leleh", "topping ada apa saja",
    "ceker ayam", "prasmanan itu apa", "paket prasmanan",
    "basreng pedas", "es teh manis", "es cincau", "es kelapa muda",
    "wedang jahe", "es cendol", "mojito mocktail", "es boba",
    "kopi susu gula aren dingin", "buka jam berapa", "last order",
    "toilet di mana", "ada musholla", "main di mana", "asap rokok di dalam",
    "parkir motor aman", "parkir mobil", "alamat lengkapnya", "maps address",
    "ada wifi", "porsinya besar", "punya voucher", "reservasi meja",
    "rapat grup", "nomor whatsapp", "promo apa saja", "bisa bayar debit",
    "bisa qris", "bisa pesan antar", "bisa bungkus", "ac nya dingin",
    "menu terlaris apa", "resto halal", "bermain di playground",
    "cara bayar qris", "harga topping", "menu camilan",
]

# Menu yang SERING dikarang AI tapi tidak ada di katalog resmi.
MENU_FIKTIF = [
    "mau pesan gado-gado", "mau pesan nasi goreng",
    "mau pesan sate", "order sushi", "mau pesan martabak", "pesan bakmi goreng",
    "mau pesan pizza", "minta ramen",
    "harga gado-gado", "berapa harga nasi goreng", "harga sate",
    "harga pizza",
]

# Kueri -> kata yang WAJIB muncul di chunk teratas.
PRESISI = [
    ("varian kuah", "kuah"), ("topping", "topping"),
    ("menu seblak", "seblak"), ("paket", "paket"),
    ("kuah jeletot", "jeletot"), ("level pedas", "pedas"),
    ("boba", "boba"), ("es kelapa", "kelapa"), ("kopi susu", "gula aren"),
    ("ceker ayam", "ceker"), ("tempat main anak", "main"),
    ("musholla", "musholla"), ("toilet", "toilet"),
    ("bayar qris", "qris"), ("kapan buka", "buka"),
    ("warung halal", "halal"), ("ruang rokok", "rokok"),
    ("vape", "vape"), ("takeaway", "takeaway"), ("promo", "promo"),
    ("basreng", "basreng"), ("wedang jahe", "jahe"),
]


def rag_files():
    if not os.path.isdir(RAG_DIR):
        return []
    return [f for f in sorted(os.listdir(RAG_DIR))
            if f.lower().endswith((".md", ".txt", ".pdf", ".docx"))]


def main():
    engine = RAGEngine(RAG_DIR)
    failures = []

    # ---------------------------------------------------------------- harga
    print("== 1. HARGA TIDAK BOLEH ADA DI DOKUMEN RAG ==")
    files = rag_files()
    if not files:
        print("  (tidak ada dokumen RAG)")
    total_harga = 0
    for name in files:
        if not name.lower().endswith((".md", ".txt")):
            continue
        with open(os.path.join(RAG_DIR, name), encoding="utf-8",
                  errors="replace") as handle:
            found = HARGA_RE.findall(handle.read())
        total_harga += len(found)
        status = "OK" if not found else f"{len(found)} TEMUAN {found[:5]}"
        print(f"  {name:<28} {status}")
        if found:
            failures.append(f"{name} masih memuat angka harga")
    print(f"  Total angka harga di RAG : {total_harga} (harus 0)")

    # ------------------------------------------------------------- presisi
    print("\n== 2. PRESISI PENCARIAN ==")
    benar = 0
    for query, wajib in PRESISI:
        hits = engine.search(query, top_k=1)
        text = hits[0]["text"] if hits else ""
        ok = wajib.lower() in text.lower()
        benar += ok
        if not ok:
            print(f"  SALAH  {query:<22} -> {text[:58]!r}")
    print(f"  Chunk teratas benar    : {benar}/{len(PRESISI)}")
    if benar < len(PRESISI):
        failures.append("ada kueri yang mengembalikan topik yang salah")

    # -------------------------------------------------------------- cakupan
    print("\n== 3. CAKUPAN (greeting / qa.json / RAG) ==")
    ambang = store.get_engine("min_score", 1.0)
    tertutup = []
    for question in PERTANYAAN:
        if match_greeting(question):
            continue
        if match_qa(question, min_score=2):
            continue
        if any(h["score"] >= ambang for h in engine.search(question)):
            continue
        tertutup.append(question)
    menjawab = len(PERTANYAAN) - len(tertutup)
    persen = 100.0 * menjawab / len(PERTANYAAN)
    print(f"  Terjawab              : {menjawab}/{len(PERTANYAAN)} ({persen:.0f}%)")
    for question in tertutup:
        print(f"  belum terjawab        : {question}")

    # ---------------------------------------------------- konteks harga AI
    print("\n== 4. KONTEKS HARGA UNTUK AI ==")
    for query, expect in [("harga kopi susu", "MINUMAN"), ("harga seblak", "SEBLAK"),
                          ("daftar harga semua", "SEBLAK"), ("harga boba", "MINUMAN"),
                          ("promo paket", "PAKET"), ("menu topping", "TOPPING")]:
        table = store.price_context_for(query)
        ok = expect.lower() in table.lower()
        ringkas = table.splitlines()[0][:44] if table else "(kosong)"
        print(f"  {query:<22} {'OK   ' if ok else 'SALAH'} -> {ringkas}")
        if not ok:
            failures.append(f"konteks harga untuk '{query}' tidak sesuai")

    # ------------------------------------------- 5. anti-karang menu (Lapis 1)
    print("\n== 5. MENU DI LUAR KATALOG TIDAK BOLEH DIKARANG ==")
    import order_store as os_mod  # noqa: E402

    engine = os_mod.order_engine
    for text in MENU_FIKTIF:
        engine._carts.clear()
        result = engine.handle("ragcheck", text)
        tertangkap = (result is not None
                      and result.get("source") == "order-unknown-item")
        status = "OK    " if tertangkap else "BOLOS "
        print(f"  {status} {text}")
        if not tertangkap:
            failures.append(f"menu di luar katalog lolos ke AI: '{text}'")
        elif "{" in result["reply"]:
            failures.append(f"balasan '{text}' masih ada placeholder mentah")

    # Lapis 2: jawaban AI yang mengarang harus tertahan saringan.
    for reply, pesan in [("Siap! Mau pesan sate ayam berapa porsi?",
                           "mau pesan sate"),
                          ("Saya adalah Antigravity, asisten pemrograman.",
                           "mau pesan gado-gado")]:
        _, alasan = engine.sanitize_ai_reply(reply, pesan)
        status = "OK    " if alasan else "BOLOS "
        print(f"  {status} saringan: {alasan or 'tidak tertahan'}")
        if not alasan:
            failures.append(f"jawaban AI tidak tertahan saringan: {pesan}")

    # Harga harus persis dari prices.json, tidak pernah diperkirakan AI.
    print("\n== 6. HARGA WAJIB DARI KATALOG ==")
    import order_store as ostore  # noqa: E402

    engine = ostore.order_engine
    for text, angka in [("harga seblak seafood", "Rp 25rb"),
                        ("berapa harga kopi susu", "Rp 12rb"),
                        ("harga ceker ayam", "Rp 8rb"),
                        ("harga paket sharing", "Rp 35rb")]:
        engine._carts.clear()
        hasil = engine.handle("harga", text)
        sumber = hasil.get("source") if hasil else None
        benar = hasil and angka in hasil["reply"]
        print(f"  {'OK    ' if benar else 'SALAH'} {text:<24} -> {sumber} {angka}")
        if not benar:
            failures.append(f"harga tidak dari katalog untuk '{text}'")

    # ---------------------------------------------------------------- hasil
    print()
    if failures:
        print("HASIL: PERLU DIPERBAIKI")
        for item in failures:
            print("  - " + item)
        return 1
    print("HASIL: SEHAT (harga tunggal, presisi baik, konteks harga benar)")
    print(f"Catatan: {len(tertutup)} pertanyaan masih dijawab 'tanya kasir' — "
          f"isi di rag/ bila perlu.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
