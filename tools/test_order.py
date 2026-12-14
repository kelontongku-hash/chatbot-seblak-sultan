"""Uji cepat mesin pemesanan (tanpa server, tanpa AI).

Jalankan:
    python tools/test_order.py
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Windows console bawaan (cp1252) tidak bisa mencetak emoji; paksa utf-8.
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import order_store as o  # noqa: E402


def check(label, got, want):
    ok = got == want
    print(("  OK   " if ok else "  FAIL ") + label)
    if not ok:
        print(f"         harap: {want!r}")
        print(f"         dapat: {got!r}")
    return ok


def parse(text):
    result = o.parse_order(text, o.order_engine._menu)
    tuples = [(i["name"], i["qty"], i["subtotal"]) for i in result["items"]]
    return tuples, result, result["items"]


def conversation_script():
    """Skenario percakapan panjang (>=60 pesan) untuk menguji kelancaran."""
    return [
        # --- pelanggan baru, memesan bertahap ---
        "halo", "mau pesan", "seblak", "seafood", "2 ya", "eh jadi 3",
        "tambah es teh", "es tehnya yang lemon", "mau sekalian boba",
        "gak usah deh bobanya", "berapa total", "ok",
        # --- basa-basi di tengah, lalu bayar ---
        "terima kasih", "toilet dimana", "ada tempat main anak?", "meja 4",
        "sudah bayar", "makasih ya",
        # --- pelanggan kedua, pesan ulang ---
        "mau pesan lagi", "paket hemat", "kopi susu aren", "1 aja",
        "kurangi 1 seblak", "berapa totalnya", "baik",
        # --- mengubah pikiran & membatalkan sebagian ---
        "tambah ceker 2", "eh jadi 2", "hapus kopi", "gak usah tehnya",
        "oke yang itu", "batal",
        # --- varia: pertanyaan umum dan sapaan campur ---
        "menu terlaris", "rekomendasi dong", "yang pedas", "harga paket sharing",
        "toilet", "jam buka", "halo lagi", "permisi",
    ]


def run_conversation():
    """Jalankan skenario panjang; laporkan kualitas percakapan."""
    print("== Simulasi percakapan panjang ==")
    sid = "percakapan-panjang"
    o.order_engine.reset(sid)

    script = conversation_script()
    problems = []
    duplicates = []
    prev_reply = None

    for index, message in enumerate(script, 1):
        reply = o.order_engine.handle(sid, message)
        if reply is None:
            text, source, total = "(ke greeting/mesin lokal)", "-", "-"
        else:
            text = reply["reply"]
            source = reply["source"]
            total = (reply.get("extra", {}).get("order") or {}).get("total_text", "-")

        # 1) tidak boleh ada balasan bot identik berurutan
        if text != "(ke greeting/mesin lokal)" and text:
            if text == prev_reply:
                duplicates.append((index, message))
            prev_reply = text

        # 2) tidak boleh menolak dengan "belum menemukan" tanpa alasan
        if text != "(ke greeting/mesin lokal)" and "belum menemukan" in text.lower():
            problems.append((index, message, "menolak tanpa alasan jelas"))

        # 3) total harus selalu sinkron dengan prices.json
        if total not in ("-", None, "belum ada pesanan"):
            expected = o.order_engine.total_text(o.order_engine.items(sid))
            if total != expected:
                problems.append(
                    (index, message, f"total tidak sinkron {total} vs {expected}")
                )

        print(f"  [{index:2}] {message:<28} | {source:<14} | {total:<16} | {text.replace(chr(10), ' ')[:60]}")

    print(f"\n  Total pesan: {len(script)}")
    print(f"  Balasan identik berurutan : {len(duplicates)}")
    print(f"  Masalah terdeteksi        : {len(problems)}")
    for item in duplicates:
        print(f"    - duplikat di #{item[0]}: {item[1]!r}")
    for item in problems:
        print(f"    - masalah di #{item[0]}: {item[1]!r} -> {item[2]}")
    return len(duplicates) == 0 and len(problems) == 0


def run_catalog_guard(counters):
    """AI tidak boleh mengarang menu. Dijaga deterministik, sebelum AI."""
    passed, total = counters
    E = o.order_engine

    fiktif = [
        "mau pesan gado-gado", "mau pesan nasi goreng",
        "mau pesan pizza dong", "mau pesan sate", "pesan soto",
        "pesan bakmi goreng", "mau gado gado 2 porsi", "order sushi",
        "mau pesan martabak", "tambah bakmi 3", "bisa pesan gado-gado gak?",
        "mau_order burger", "minta ramen", "mau pesan spaghetti",
    ]
    aman = [
        "mau pesan 2 porsi", "mau pesan apa yang enak", "rekomendasi dong", "cara pesan?",
        "mau pesan yang sama kayak tadi", "pilih yang paling enak", "mau pesan seblak seafood",
        "berapa harga kopi susu", "bisa pesan antar?", "total berapa", "kasih tahu menu dong",
        "apakah ada parking?", "ada wifi?", "bisa reservasi?", "no hp berapa?",
        "kamu bisa apa?", "terima kasih", "jam buka?", "level pedasnya berapa?",
    ]

    # Menu fiktif harus ditolak, bukan dikarang.
    for text in fiktif:
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        ok = r is not None and r.get("source") == "order-unknown-item"
        passed += check("tolak menu fiktif: %r" % text, ok, True)
        if ok:
            total += 1
            passed += check("  ... harmfulitas: '%s'" % text,
                            "belum" in r["reply"] or "tidak ada" in r["reply"], True)
            total += 1
            passed += check("  ... tak ada placeholder mentah",
                            "{" in r["reply"], False)

    # Pesan biasa tidak boleh ikut tertangkap.
    for text in aman:
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        caught = r is not None and r.get("source") == "order-unknown-item"
        passed += check("jangan blokir: %r" % text, caught, False)

    # Pesanan campuran: yang sah dicatat, yang fiktif disebut -- tidak dikarang.
    E._carts.clear()
    r = E.handle("guard", "mau 1 seblak seafood sama sate 2")
    total += 1
    passed += check("campuran: item sah tetap tercatat",
                    [i["name"] for i in E.items("guard")], ["Seblak Seafood"])
    total += 1
    passed += check("campuran: nama fiktif disebut apa adanya",
                    "sate" in r["reply"] and "seafood" in r["reply"].lower(), True)
    total += 1
    passed += check("campuran: tidak ada placeholder mentah",
                    "{" in r["reply"], False)

    # Lapis 2: saringan jawaban AI.
    E._carts.clear()
    bocor = E.sanitize_ai_reply(
        "Halo! Saya adalah Antigravity, asisten AI yang fokus pada pemrograman dan coding.",
        "mau pesan gado-gado")
    total += 1
    passed += check("tangkap kebocoran persona", bocor[1], "persona-leak")
    total += 1
    passed += check("  ... diganti jangkar ulang", "Seblak Sultan" in bocor[0], True)

    bocor = E.sanitize_ai_reply(
        "Maaf, tapi Anda belum menyebutkan dari tempat atau bisnis apa "
        "yang ingin diketahui jam bukanya.", "jam buka apa")
    total += 1
    passed += check("tangkap 'bisnis apa'", bocor[1], "persona-leak")

    karangan = E.sanitize_ai_reply(
        "Siap Kak! Mau pesan sate ayam berapa porsi?", "mau pesan sate ayam")
    total += 1
    passed += check("tangkap karangan menu", karangan[1], "hallucinated-menu")
    total += 1
    passed += check("  ... diganti jawaban aman",
                    "belum" in karangan[0] or "tidak ada" in karangan[0], True)

    bersih, alasan = E.sanitize_ai_reply(
        "Seblak pedasnya Mantap ya Kak, harganya Rp 25rb.", "berapa harga seblak")
    total += 1
    passed += check("jawaban bersih tidak diutak-atik", (bersih, alasan),
                    ("Seblak pedasnya Mantap ya Kak, harganya Rp 25rb.", None))

    # Harga WAJIB dari prices.json -- AI pernah menjawab 'Rp10rb-25rb'.
    for text, harus in [("harga seblak seafood", "Rp 25rb"),
                        ("berapa harga kopi susu", "Rp 12rb"),
                        ("harga boba", "Rp 12rb"),
                        ("harga dumpling", "Rp 7rb")]:
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        passed += check("harga resmi: %r" % text,
                        r.get("source") if r else None, "price-item")
        total += 1
        passed += check("  ... angka benar (%s)" % harus,
                        harus in (r["reply"] if r else ""), True)

    # Harga menu fiktif juga harus ditolak, bukan diperkirakan.
    for text in ("harga sate", "berapa harga gado-gado", "berapa harga nasi goreng",
                 "harga pizza"):
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        caught = r is not None and r.get("source") == "order-unknown-item"
        passed += check("tolak harga menu fiktif: %r" % text, caught, True)

    # Pertanyaan umum tidak boleh salah jadi "menu tidak ada".
    for text in ("level pedasnya berapa?", "jam berapa buka", "ukuran paketnya berapa?",
                 "rasanya pedas semua?", "harga semua"):
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        caught = r is not None and r.get("source") == "order-unknown-item"
        passed += check("jangan tolak pertanyaan umum: %r" % text, caught, False)

    # Pertanyaan fasilitas TIDAK boleh salah jadi "menu tidak ada".
    # (Regresi nyata: 'ada musholla' sempat dijawab "musholla belum ada".)
    for text in ("ada musholla", "ada mushola", "toilet di mana",
                 "tempat main anak", "wc di mana", "parkir motor aman",
                 "bermain di mana", "sholat di mana", "main di mana",
                 "ada area keluarga", "nama paketnya apa", "ada promo?",
                 "buka jam berapa", "jam tutup", "level pedasnya berapa",
                 "rasanya pedas semua?", "ukuran paketnya berapa?"):
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        caught = r is not None and r.get("source") == "order-unknown-item"
        passed += check("jangan tolak fasilitas: %r" % text, caught, False)

    # Permintaan daftar menu dilayani katalog, bukan AI (tidak pernah dikarang).
    for text, harus_ada in [("menu seblak apa aja", "Seblak Kuah Klasik"),
                            ("paket apa aja", "Paket Hemat"),
                            ("lihat menu minuman", "Es Teh Manis"),
                            ("menu topping apa aja", "Ceker Ayam")]:
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        passed += check("daftar katalog: %r" % text,
                        r.get("source") if r else None, "catalog-list")
        total += 1
        passed += check("  ... isi dari katalog resmi",
                        harus_ada.lower() in r["reply"].lower(), True)

    for text in ("menu terlaris apa", "berapa harga seblak seafood",
                 "mau pesan seblak seafood", "kasih tahu menu dong"):
        E._carts.clear()
        r = E.handle("guard", text)
        total += 1
        caught = r is not None and r.get("source") == "catalog-list"
        passed += check("jangan jadi daftar katalog: %r" % text, caught, False)

    # Penegakan: AI tidak boleh dipanggil untuk pesanan menu fiktif.
    try:
        import app as app_mod
    except Exception as exc:  # pragma: no cover
        print("  WARN  tidak bisa import app: %s" % exc)
        return passed, total

    # Pesanan menu fiktif harus ditolak penjaga katalog (murni lokal, tanpa AI).
    for text in ("mau pesan gado-gado", "mau pesan sate"):
        client = app_mod.app.test_client()
        data = client.post("/api/chat", json={"message": text}).get_json()
        total += 1
        passed += check("  sumber jawaban %r" % text, data.get("source"),
                        "order-unknown-item")

    return passed, total


def main():
    print("== Parser pesanan ==")
    passed = 0
    total = 0
    cases = [
        ("mau 2 seblak seafood sama es teh manis",
         [("Seblak Seafood", 2, 50000), ("Es Teh Manis", 1, 5000)]),
        ("seblak kuah klasik 3 porsi",
         [("Seblak Kuah Klasik (Original)", 3, 45000)]),
        ("2 basreng pedas, 1 es boba",
         [("Basreng Pedas", 2, 24000), ("Es Boba / Bubble Tea", 1, 12000)]),
        ("es kopi susu gula aren 2 gelas",
         [("Es Kopi Susu Gula Aren", 2, 24000)]),
        ("paket hemat 1",
         [("Paket Hemat (Seblak + Mi + Kerupuk)", 1, 18000)]),
        ("dua porsi ceker ayam",
         [("Ceker Ayam", 2, 16000)]),
        ("seblak seafod 1",
         [("Seblak Seafood", 1, 25000)]),
        ("tambah 1 siomay sama batagor 2",
         [("Siomay", 1, 6000), ("Batagor", 2, 12000)]),
    ]
    for text, want in cases:
        got, _, _ = parse(text)
        total += 1
        passed += check(f"{text!r}", got, want)

    print("\n== Total & format ==")
    _, _, items = parse("2 seblak seafood sama es teh manis")
    total += 1
    passed += check("total 2 seafood + es teh", o.order_engine.total(items), 55000)
    total += 1
    passed += check("format rupiah 55000", o.order_engine.total_text(items), "Rp 55rb")
    total += 1
    passed += check("format rupiah 15000",
                    o.store.format_price(15000), "Rp 15rb")

    print("\n== Alur percakapan (state machine) ==")
    sid = "unit-test"
    o.order_engine.reset(sid)

    r = o.order_engine.handle(sid, "mau 2 seblak seafood sama es teh manis")
    total += 1
    passed += check("tambah -> order-add", r["source"], "order-add")
    total += 1
    passed += check("tambah -> stage", r["extra"]["order"]["stage"], "menunggu_konfirmasi")

    r = o.order_engine.handle(sid, "berapa totalnya")
    total += 1
    passed += check("tanya total -> order-total", r["source"], "order-total")

    r = o.order_engine.handle(sid, "tambah 1 kopi susu gula aren")
    total += 1
    passed += check("tambah lagi -> total 67000", r["extra"]["order"]["total"], 67000)

    r = o.order_engine.handle(sid, "ok")
    total += 1
    passed += check("konfirmasi 'ok' -> order-confirm", r["source"], "order-confirm")
    total += 1
    passed += check("konfirmasi -> stage", r["extra"]["order"]["stage"], "dikonfirmasi")
    total += 1
    passed += check("pesan bayar ke kasir ada", "kasir" in r["reply"].lower(), True)

    r = o.order_engine.handle(sid, "terima kasih")
    total += 1
    passed += check("'terima kasih' dilempar ke greeting/AI", r, None)

    r = o.order_engine.handle(sid, "sudah bayar")
    total += 1
    passed += check("'sudah bayar' -> order-paid", r["source"], "order-paid")

    print("\n== Hapus, batal, ambigu ==")
    sid = "unit-test-2"
    o.order_engine.reset(sid)
    o.order_engine.handle(sid, "2 seblak seafood sama 1 es teh manis")
    r = o.order_engine.handle(sid, "hapus seafood")
    total += 1
    passed += check("hapus seafood -> sisa 5000", r["extra"]["order"]["total"], 5000)

    r = o.order_engine.handle(sid, "batal")
    total += 1
    passed += check("batal -> order-cancel", r["source"], "order-cancel")
    total += 1
    passed += check("batal -> keranjang kosong", o.order_engine.items(sid), [])

    r = o.order_engine.handle(sid, "mau seblak")
    total += 1
    passed += check("'mau seblak' -> tanya balik", r["source"], "order-ask")

    r = o.order_engine.handle(sid, "halo")
    total += 1
    passed += check("'halo' bukan pesanan", r, None)

    # Tanya harga boleh dijawab, tapi TIDAK boleh tercatat sebagai pesanan.
    r = o.order_engine.handle(sid, "berapa harga seblak seafood")
    total += 1
    passed += check("tanya harga tanpa keranjang bukan pesanan",
                    o.order_engine.items(sid), [])

    r = o.order_engine.handle(sid, "ok")
    total += 1
    passed += check("'ok' tanpa keranjang -> order-empty", r["source"], "order-empty")
    total += 1
    passed += check("'ok' tanpa keranjang -> sebut pesan apa",
                    "kosong" in r["reply"].lower(), True)

    # "lihat isi menu" boleh dijawab (katalog/AI), tapi TIDAK boleh
    # tercatat sebagai pesanan. Dahulu ini diuji dengan `r is None`.
    r = o.order_engine.handle(sid, "menu seblak ada apa aja")
    total += 1
    passed += check("tanya daftar menu bukan pesanan",
                    o.order_engine.items(sid), [])

    r = o.order_engine.handle(sid, "berapa totalnya")
    total += 1
    passed += check("total tanpa keranjang -> order-empty", r["source"], "order-empty")

    # Hapus item yang tidak ada di pesanan -> beri tahu, jangan diam
    sid = "unit-test-3"
    o.order_engine.reset(sid)
    o.order_engine.handle(sid, "3 es teh manis")
    r = o.order_engine.handle(sid, "hapus seafood")
    total += 1
    passed += check("hapus item tak ada -> order", r["source"], "order")
    total += 1
    passed += check("hapus item tak ada -> sebut belum ada",
                    "belum" in r["reply"].lower(), True)
    total += 1
    passed += check("hapus item tak ada -> total tetap", r["extra"]["order"]["total"], 15000)

    # --- Pemahaman bahasa sehari-hari (Bagian A) ---
    print("\n== Bahasa sehari-hari ==")
    sid = "unit-test-4"
    o.order_engine.reset(sid)
    o.order_engine.handle(sid, "seblak seafood 1")
    r = o.order_engine.handle(sid, "2 ya")
    total += 1
    passed += check("'2 ya' -> order-qty", r["source"], "order-qty")
    total += 1
    passed += check("'2 ya' -> jadi 2", r["extra"]["order"]["total"], 50000)

    r = o.order_engine.handle(sid, "eh jadi 3")
    total += 1
    passed += check("'eh jadi 3' -> 3 porsi", r["extra"]["order"]["total"], 75000)

    r = o.order_engine.handle(sid, "yang tadi 2")
    total += 1
    passed += check("'yang tadi 2' -> balik 2", r["extra"]["order"]["total"], 50000)

    # Sufiks -nya: 'bobanya' harus mengenali menu 'boba'
    o.order_engine.handle(sid, "mau sekalian boba")
    r = o.order_engine.handle(sid, "gak usah deh bobanya")
    total += 1
    passed += check("'gak usah bobanya' -> hapus boba", r["source"], "order-remove")
    total += 1
    passed += check("boba terhapus -> total 50000",
                    r["extra"]["order"]["total"], 50000)

    # Menyebut ulang item yang sudah ada tidak boleh digandakan
    r = o.order_engine.handle(sid, "seafoodnya yang itu")
    total += 1
    passed += check("sebut ulang tidak menggandakan",
                    r["extra"]["order"]["total"], 50000)

    # Nomor meja
    r = o.order_engine.handle(sid, "meja 7")
    total += 1
    passed += check("'meja 7' -> order-table", r["source"], "order-table")
    total += 1
    passed += check("meja tersimpan", o.order_engine.table(sid), "7")
    r = o.order_engine.handle(sid, "ok")
    total += 1
    passed += check("meja muncul di struk", "Meja: 7" in r["reply"], True)

    # Basa-basi di tengah pesanan tidak merusak keranjang
    before = o.order_engine.total_text(o.order_engine.items(sid))
    r = o.order_engine.handle(sid, "halo")
    total += 1
    passed += check("'halo' di tengah pesanan -> ke greeting", r, None)
    total += 1
    passed += check("keranjang utuh setelah 'halo'",
                    o.order_engine.total_text(o.order_engine.items(sid)), before)

    # Konfirmasi berulang tidak boleh mengulang kalimat identik
    first = o.order_engine.handle(sid, "baik")
    second = o.order_engine.handle(sid, "siap")
    total += 1
    passed += check("balasan konfirmasi tidak identik",
                    first["reply"] != second["reply"], True)

    passed, total = run_catalog_guard((passed, total))

    print(f"\n== Hasil: {passed}/{total} lulus ==")
    print()
    conv_ok = run_conversation()
    if not conv_ok:
        print("\nSIMULASI PERCAKAPAN: ADA MASALAH")
    else:
        print("\nSIMULASI PERCAKAPAN: LANCAR (tanpa duplikat, total konsisten)")
    return 0 if (passed == total and conv_ok) else 1


if __name__ == "__main__":
    sys.exit(main())
