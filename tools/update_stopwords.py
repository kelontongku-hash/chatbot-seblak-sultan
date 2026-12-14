"""Unduh dataset stopwords Indonesia + Inggris dari GitHub ke data/stopwords.txt.

Sumber: repositori stopwords-iso yang terpelihara
  https://github.com/stopwords-iso/stopwords-id
  https://github.com/stopwords-iso/stopwords-en

Dijalankan manual:
    python tools/update_stopwords.py

Hasilnya digabung dengan isi data/stopwords.txt yang sudah ada
(tanpa duplikat), lalu disimpan kembali dengan satu kata per baris.
"""

import os
import sys
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(BASE_DIR, "data", "stopwords.txt")

SOURCES = {
    "id": "https://raw.githubusercontent.com/stopwords-iso/stopwords-id/master/stopwords-id.txt",
    "en": "https://raw.githubusercontent.com/stopwords-iso/stopwords-en/master/stopwords-en.txt",
}


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "chatbot-update-stopwords"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8")


def load_existing():
    if not os.path.isfile(DATA_FILE):
        return set()
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        return {w.strip().lower() for w in f if w.strip()}


def main():
    os.makedirs(os.path.dirname(DATA_FILE), exist_ok=True)
    words = load_existing()
    for lang, url in SOURCES.items():
        try:
            text = fetch(url)
        except Exception as exc:
            print(f"[!] Gagal unduh {lang}: {exc}")
            continue
        received = {w.strip().lower() for w in text.split() if w.strip()}
        added = received - words
        words |= received
        print(f"[+] {lang}: {len(received)} stopword diterima, {len(added)} baru")

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        f.write("# Stopwords bahasa Indonesia + Inggris (sumber: stopwords-iso di GitHub)\n")
        f.write("# Satu kata per baris. Baris diawali '#' diabaikan.\n")
        for w in sorted(words):
            f.write(w + "\n")
    print(f"[+] Tersimpan {len(words)} stopword di {DATA_FILE}")


if __name__ == "__main__":
    if sys.version_info >= (3, 9):
        pass
    main()