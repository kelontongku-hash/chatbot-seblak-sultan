"""Riwayat percakapan per chat_id: satu berkas JSON di data/chats/.

ESENSIAL SAJA — modul ini hanya menyimpan & mengembalikan pesan.
Kalimat user/jawaban bot tidak ditulis di kode; angka tuning
(max pesan, TTL) dibaca dari data/engine.json lewat data_store.store.

Dipakai app.py untuk:
  - mencatat setiap giliran chat (pertanyaan -> jawaban),
  - memulihkan riwayat saat halaman dimuat ulang (GET /api/chat/history),
  - menandai sesi selesai saat pesanan lunas, dan
  - memutuskan kapan riwayat dianggap sesi lama (idle > session_idle_minutes).

Pola penyimpanan mengikuti keranjang pesanan di order_store.py:
kunci = chat_id (cookie sesi anonim), nilai = daftar pesan + status.
"""

import json
import os
import threading
import time

from data_store import store

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CHATS_DIR = os.path.join(BASE_DIR, "data", "chats")

_ENCODINGS = ("utf-8", "latin-1")

_LOCK = threading.Lock()


def _max_messages():
    return int(store.get_engine("chat_history_max_messages", 50) or 50)


def _ttl_seconds():
    hours = store.get_engine("chat_history_ttl_hours", 24)
    try:
        return max(0, int(hours)) * 3600
    except (TypeError, ValueError):
        return 24 * 3600


def _idle_seconds():
    """Batas menganggur sebelum sesi dianggap pengunjung baru (menit)."""
    try:
        return max(0, int(store.get_engine("session_idle_minutes", 20))) * 60
    except (TypeError, ValueError):
        return 20 * 60


def _safe_chat_id(chat_id):
    """Hanya karakter heksadesimal yang boleh jadi nama berkas."""
    text = str(chat_id or "").strip()
    return text if text and all(c in "0123456789abcdef" for c in text) else ""


def _path(chat_id):
    return os.path.join(CHATS_DIR, f"{chat_id}.json")


def _read(chat_id):
    """Kembalikan (pesan, waktu_aktif_terakhir). Kosong bila lewat TTL."""
    path = _path(chat_id)
    if not os.path.isfile(path):
        return [], 0
    for encoding in _ENCODINGS:
        try:
            with open(path, "r", encoding=encoding) as f:
                data = json.load(f)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError):
            continue
        if isinstance(data, dict):
            messages = data.get("messages", [])
            updated = data.get("updated", 0)
        else:
            messages = data
            updated = 0
        if not isinstance(messages, list):
            return [], updated
        clean = []
        for m in messages:
            if not isinstance(m, dict):
                continue
            role = "assistant" if m.get("role") == "assistant" else "user"
            content = str(m.get("content", "")).strip()
            if content:
                clean.append({"role": role, "content": content})
        if time.time() - (updated or 0) <= _ttl_seconds():
            return clean, updated or 0
        return [], updated or 0
    return [], 0


def _write(chat_id, messages):
    os.makedirs(CHATS_DIR, exist_ok=True)
    tmp = _path(chat_id) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(
            {"updated": time.time(), "messages": messages[-_max_messages():]},
            f,
            ensure_ascii=False,
            indent=2,
        )
    os.replace(tmp, _path(chat_id))


class ChatStore:
    """Penyimpan riwayat chat per chat_id (berkas JSON, aman multi-thread)."""

    def exchange(self, chat_id, question, reply):
        """Catat satu giliran: pertanyaan user + jawaban bot (1 tulisan)."""
        cid = _safe_chat_id(chat_id)
        if not cid or not str(question or "").strip():
            return
        with _LOCK:
            messages, _ = _read(cid)
            if str(question).strip():
                messages.append({"role": "user", "content": str(question).strip()})
            if str(reply or "").strip():
                messages.append({"role": "assistant", "content": str(reply).strip()})
            _write(cid, messages)
        self._prune()

    def messages(self, chat_id):
        """Pesan terakhir untuk chat_id (maks chat_history_max_messages)."""
        cid = _safe_chat_id(chat_id)
        if not cid:
            return []
        with _LOCK:
            return _read(cid)[0]

    def mark_closed(self, chat_id):
        """Tandai sesi selesai (pesanan lunas) -> giliran pesan berikutnya
        diperlakukan sebagai pengunjung baru."""
        cid = _safe_chat_id(chat_id)
        if not cid:
            return
        path = _path(cid)
        with _LOCK:
            if not os.path.isfile(path):
                return
            try:
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except (json.JSONDecodeError, UnicodeDecodeError, OSError):
                return
            if isinstance(data, dict):
                data["closed"] = True
                try:
                    tmp = path + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(data, f, ensure_ascii=False, indent=2)
                    os.replace(tmp, path)
                except OSError:
                    pass

    def needs_new_session(self, chat_id):
        """True bila riwayat harus dimulai ulang: sesi ditutup (pesanan
        selesai) ATAU menganggur melewati session_idle_minutes."""
        cid = _safe_chat_id(chat_id)
        if not cid:
            return False
        path = _path(cid)
        try:
            with open(path, "r", encoding="utf-8") as f:
                if json.load(f).get("closed"):
                    return True
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            pass
        idle = _idle_seconds()
        if idle <= 0:
            return False
        with _LOCK:
            messages, updated = _read(cid)
        return bool(messages) and (time.time() - updated) > idle

    def clear(self, chat_id):
        """Hapus riwayat satu sesi chat."""
        cid = _safe_chat_id(chat_id)
        if not cid:
            return
        with _LOCK:
            try:
                os.remove(_path(cid))
            except OSError:
                pass

    def _prune(self):
        """Buang berkas riwayat yang sudah lewat TTL (panggil hemat: saat tulis)."""
        now = time.time()
        ttl = _ttl_seconds()
        try:
            names = os.listdir(CHATS_DIR)
        except OSError:
            return
        for name in names:
            if not name.endswith(".json"):
                continue
            path = os.path.join(CHATS_DIR, name)
            try:
                if now - os.path.getmtime(path) > ttl:
                    os.remove(path)
            except OSError:
                continue


chat_history = ChatStore()
