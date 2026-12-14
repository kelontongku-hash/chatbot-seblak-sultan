"""Verifikasi percakapan lewat HTTP sungguhan (bukan test client Flask).

Menjalankan server Flask di dalam thread, lalu mengirim puluhan pesan lewat
cookie session sungguhan supaya alur keranjang per pelanggan ikut diuji
seperti kondisi nyata.

Jalankan:
    python tools/check_live.py
"""

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from http.cookiejar import CookieJar

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

import app as application  # noqa: E402

PORT = 5099
BASE = f"http://127.0.0.1:{PORT}"

SCRIPT = [
    "halo", "assalamualaikum", "mau pesan", "seblak", "seafood", "2 ya",
    "eh jadi 3", "tambah es teh", "es teh manis", "mau sekalian boba",
    "gak usah deh bobanya", "kopi susu aren", "paket hemat", "meja 12",
    "berapa totalnya", "ok", "terima kasih banyak", "toilet dimana",
    "sudah bayar", "siap", "mau pesan lagi", "seafood 2", "yang tadi 3",
    "hapus seafood", "oke yang itu", "batal", "menu terlaris",
    "rekomendasi dong", "jam buka apa", "permisi", "mau pesan",
    "basreng pedas", "tambah 1 ceker ayam", "kurangi 1 ceker", "hapus ceker",
    "ok", "terima kasih", "halo lagi", "paket sharing",
    "kurangi 1 paket", "total berapa", "ok", "meja 3", "sudah bayar",
    "terima kasih ya", "sampai jumpa", "halo", "apa kabar", "makasih ya",
    "sudah bayar", "permisi", "menu topping apa aja", "harga seblak seafood",
    "terima kasih",
]


def wait_for_server(timeout=25.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            urllib.request.urlopen(f"{BASE}/api/health", timeout=1)
            return True
        except Exception:
            time.sleep(0.4)
    return False


def chat(opener, message, attempts=2):
    """Kirim satu pesan. Retry sekali bila koneksi ke server AI lokal putus
    (permukaan LLM lokal kadang menutup koneksi mendadak)."""
    payload = json.dumps({"message": message}).encode("utf-8")
    last_error = None
    for _ in range(attempts):
        request = urllib.request.Request(
            f"{BASE}/api/chat",
            data=payload,
            headers={"Content-Type": "application/json"},
        )
        try:
            with opener.open(request, timeout=90) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:  # noqa: PERF203
            last_error = exc
            time.sleep(1.0)
    raise last_error


def main():
    application.app.config["TESTING"] = False
    threading.Thread(
        target=lambda: application.app.run(
            host="127.0.0.1", port=PORT, debug=False, use_reloader=False
        ),
        daemon=True,
    ).start()

    if not wait_for_server():
        print("Server gagal dijalankan")
        return 1

    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(CookieJar())
    )
    duplicates, problems, empty = [], [], []
    previous = None
    print("== Percakapan HTTP nyata ==")
    for index, message in enumerate(SCRIPT, 1):
        try:
            data = chat(opener, message)
        except Exception as exc:  # noqa: BLE001
            problems.append((index, message, f"error: {exc}"))
            continue
        reply = data.get("reply") or ""
        source = data.get("source") or "-"
        order = data.get("order") or {}
        total = order.get("total_text") or "-"

        if not reply.strip():
            empty.append((index, message))
        if reply and reply == previous:
            duplicates.append((index, message))
        if reply:
            previous = reply
        if source.startswith("order") and "belum menemukan" in reply.lower():
            problems.append((index, message, "menolak tanpa alasan"))

        print(f"  [{index:2}] {message:<26} | {source:<13} | {total:<15} | "
              f"{reply.replace(chr(10), ' ')[:56]}")

    print(f"\n  Total pesan               : {len(SCRIPT)}")
    print(f"  Balasan kosong            : {len(empty)}")
    print(f"  Balasan identik berurutan : {len(duplicates)}")
    print(f"  Masalah                   : {len(problems)}")
    for item in duplicates:
        print(f"    - duplikat #{item[0]}: {item[1]!r}")
    for item in problems:
        print(f"    - masalah  #{item[0]}: {item[1]!r} -> {item[2]}")

    ok = not empty and not duplicates and not problems
    print("\nHASIL: " + ("LANCAR" if ok else "PERLU DIPERBAIKI"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
