# Uji cepat: akurasi jawaban mode LOKAL (tanpa AI) dari rag/seblak-sultan.md.
# Jalankan: python tools/test_rag_local.py
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from rag_engine import RAGEngine  # noqa: E402

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

CASES = [
    ("password wifi apa?", "sultanwifi2026"),
    ("wifi nya apa kak", "sultanwifi2026"),
    ("sandi wifi internet", "sultanwifi2026"),
    ("connect wifi gimana", "sultanwifi2026"),
    ("nama wifi apa", "SeblakSultan"),
    ("musholla di mana?", "lantai 2"),
    ("tempat sholat", "musholla"),
    ("ada mukena gak?", "mukena"),
    ("ada tempat bermain anak?", "family"),
    ("bawa balita boleh?", "anak"),
    ("playground di mana", "main"),
    ("toilet di mana?", "lorong"),
    ("kamar kecil", "toilet"),
    ("menu makanan apa aja?", "seblak"),
    ("menu makanan apa saja", "prasmanan"),
    ("menu seblak ada apa saja", "Klasik"),
    ("topping apa saja?", "ceker"),
    ("ada camilan?", "Basreng"),
    ("menu minuman", "Teh"),
    ("ada kopi?", "Aren"),
    ("boba ada?", "Boba"),
    ("es teh apa aja", "Teh"),
    ("daftar harga", "Harga"),
    ("harga seblak berapa", "15"),
    ("harga minuman berapa", "Rp"),
    ("jam buka sampai kapan", "22"),
    ("halal gak?", "halal"),
    ("cara bayar QRIS gimana", "QRIS"),
    ("bisa pakai kartu?", "debit"),
    ("cara pesan", "sebut"),
    ("rekomendasi dong", "pedas"),
    ("aku mau komplain", "kasir"),
    ("pesanan salah nih", "kasir"),
    ("mau ketemu admin", "kasir"),
    ("kamu siapa", "Seblak Sultan"),
    ("gak jadi deh", "apa-apa"),
    ("makasih ya", "Sama-sama"),
    ("iya", "bisa saya bantu"),
    ("oke", "Siap"),
    ("alamat di mana", "Maps"),
    ("promo apa hari ini", "promo"),
    ("bisa diantar?", "ojek"),
    ("bungkus ya", "bungkus"),
    ("tepatnya di mana arah warung", "Maps"),
    ("last order jam berapa", "21"),
    ("paket hemat isinya", "paket"),
]


def main():
    rag = RAGEngine(os.path.join(BASE, "rag"))
    rag.rebuild()
    print("total chunk:", len(rag.chunks))
    gagal = []
    for q, kunci in CASES:
        a = rag.answer_local(q) or ""
        ok = kunci.lower() in a.lower() and "belum nemu" not in a and "belum ada dokumen" not in a
        if not ok:
            gagal.append((q, kunci, a[:130]))
        print(("OK  " if ok else "MISS"), repr(q))
    print()
    print(f"Lulus {len(CASES) - len(gagal)}/{len(CASES)}")
    for q, k, a in gagal:
        print(" MISS:", q, "| berharap:", k, "| dapat:", a)
    return 1 if gagal else 0


if __name__ == "__main__":
    raise SystemExit(main())
