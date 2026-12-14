"""Server utama: halaman chat berbasis RAG lokal + panel admin dengan login.

ESENSIAL SAJA — seluruh kalimat jawaban dibaca dari data/ dan rag/
lewat data_store.store. Tidak ada string bahasa tampil di file ini.
"""

import hashlib
import json
import logging
import os
import uuid
from datetime import timedelta

from flask import Flask, jsonify, render_template, request, session
from werkzeug.utils import secure_filename

from chat_store import chat_history
from data_store import store
from order_store import order_engine
from rag_engine import SUPPORTED_EXTENSIONS, RAGEngine, match_greeting

app = Flask(__name__)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(BASE_DIR, "config.json")
RAG_DIR = os.path.join(BASE_DIR, "rag")


def _hash_pwd(pw):
    return hashlib.sha256(pw.encode()).hexdigest()


def _defaults():
    return {
        "admin_password_hash": _hash_pwd("admin123"),
        "order_enabled": True,
    }


def load_config():
    cfg = _defaults()
    if os.path.isfile(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                cfg.update(json.load(f))
        except Exception:
            pass
    else:
        save_config(cfg)
    return cfg


def save_config(cfg):
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2, ensure_ascii=False)
    os.replace(tmp, CONFIG_PATH)


def _persist_secret_key():
    """Secret key persisten: disimpan di config.json agar cookie chat_id
    (sesi pelanggan & login admin) tidak hangus setiap server direstart."""
    cfg = load_config()
    key = str(cfg.get("secret_key") or "").strip()
    if not key:
        key = os.urandom(24).hex()
        cfg["secret_key"] = key
        save_config(cfg)
    return key


app.secret_key = _persist_secret_key()
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=30)


rag = RAGEngine(RAG_DIR)


def _is_admin():
    return bool(session.get("admin"))


def _chat_id():
    """ID sesi anonim pelanggan untuk keranjang pesanan (bukan login admin)."""
    key = store.get_engine("order_session_cookie", "chat_id")
    chat_id = session.get(key)
    if not chat_id:
        chat_id = uuid.uuid4().hex
        session[key] = chat_id
    # Cookie permanen (30 hari) supaya riwayat chat & keranjang bertahan
    # lintas buka-tutup browser, bukan hilang saat peramban ditutup.
    session.permanent = True
    return chat_id


def _auth_required(fn):
    from functools import wraps

    @wraps(fn)
    def wrapper(*a, **kw):
        if not _is_admin():
            return jsonify({"error": store.error("need_login")}), 401
        return fn(*a, **kw)

    return wrapper


# ===================================================================
# Frontend
# ===================================================================

@app.route("/")
def index():
    return render_template("index.html")


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    question = (data.get("message") or "").strip()
    if not question:
        return jsonify({"reply": ""}), 400

    cfg = load_config()
    chat_id = _chat_id()

    # Sesi menganggur terlalu lama -> pengunjung baru: riwayat & keranjang
    # dibuang, frontend diberi tahu agar layarnya ikut dibersihkan.
    new_session = _reset_if_idle(chat_id)

    # Pesanan dulu: harga & total dihitung Python dari data/prices.json.
    if cfg.get("order_enabled", True):
        try:
            order = order_engine.handle(chat_id, question)
        except Exception as e:  # mesin pesanan tidak boleh mematikan chat
            logging.warning("Mesin pesanan gagal: %s", e)
            order = None
        if order:
            payload = {"reply": order["reply"], "source": order["source"]}
            payload.update(order.get("extra", {}))
            return _chat_reply(chat_id, question, payload, new_session)

    # Sapaan murni: jawab langsung dari data (hemat + konsisten).
    greeting = match_greeting(question)
    if greeting:
        return _chat_reply(
            chat_id,
            question,
            {"reply": greeting, "source": "greeting"},
            new_session,
        )

    # Semua jawaban lain: mesin lokal (qa.json + dokumen RAG + prices.json).
    return _chat_reply(
        chat_id,
        question,
        {"reply": rag.answer_local(question), "source": "local"},
        new_session,
    )


def _reset_if_idle(chat_id):
    """True (dan sesi dibersihkan) bila riwayat sudah tidak relevan lagi:
    pesanan selesai (sesi ditutup) ATAU pengunjung menganggur melewati
    session_idle_minutes. Riwayat chat DAN keranjang dimulai baru."""
    try:
        if not chat_history.needs_new_session(chat_id):
            return False
        chat_history.clear(chat_id)
        order_engine.reset(chat_id)
        logging.info("Sesi selesai/idle -> mulai baru: %s", chat_id[:8])
        return True
    except Exception as e:
        logging.warning("Pemeriksaan sesi gagal (diabaikan): %s", e)
        return False


def _chat_reply(chat_id, question, payload, new_session=False):
    """Satu titik pencatatan riwayat untuk semua jalur jawaban
    (pesanan/sapaan/lokal), lalu kirim balasannya."""
    try:
        chat_history.exchange(chat_id, question, payload.get("reply", ""))
        # Pesanan lunas = sesi selesai: giliran berikutnya pengunjung baru.
        if payload.get("source") == "order-done":
            chat_history.mark_closed(chat_id)
    except Exception as e:  # pencatatan tidak boleh mematikan chat
        logging.warning("Riwayat chat gagal disimpan: %s", e)
    if new_session:
        payload["new_session"] = True
    return jsonify(payload)


@app.get("/api/chat/history")
def chat_history_api():
    """Riwayat sesi ini untuk dipulihkan frontend saat halaman dimuat."""
    chat_id = _chat_id()
    if _reset_if_idle(chat_id):
        return jsonify({"messages": []})
    return jsonify({"messages": chat_history.messages(chat_id)})


@app.post("/api/chat/clear")
def chat_clear():
    """Mulai sesi baru secara manual (tombol 'Chat Baru' di frontend)."""
    chat_id = _chat_id()
    chat_history.clear(chat_id)
    order_engine.reset(chat_id)
    return jsonify({"ok": True})


@app.get("/api/health")
def health():
    return jsonify({"status": "ok"})


@app.get("/api/ui-text")
def ui_text():
    client = store.ui.get("client", {}) if isinstance(store.ui, dict) else {}
    js = "window.UI_TEXT = " + json.dumps(client, ensure_ascii=False) + ";"
    ph = client.get("input_placeholder", "")
    if ph:
        js += (
            "document.addEventListener('DOMContentLoaded',function(){"
            "var i=document.getElementById('message-input');"
            "if(i){i.placeholder=" + json.dumps(ph, ensure_ascii=False) + ";}});"
        )
    return app.response_class(js, mimetype="application/javascript")


# ===================================================================
# Admin auth
# ===================================================================

@app.route("/admin")
def admin_page():
    return render_template("admin.html")


@app.post("/api/admin/login")
def admin_login():
    data = request.get_json(silent=True) or {}
    pw = (data.get("password") or "").strip()
    cfg = load_config()
    if not pw or _hash_pwd(pw) != cfg.get("admin_password_hash"):
        return jsonify({"error": store.error("wrong_password")}), 401
    session["admin"] = True
    return jsonify({"ok": True})


@app.post("/api/admin/logout")
def admin_logout():
    session.pop("admin", None)
    return jsonify({"ok": True})


@app.get("/api/admin/session")
def admin_session():
    return jsonify({"logged_in": _is_admin()})


# ===================================================================
# Admin settings
# ===================================================================

@app.put("/api/admin/settings")
@_auth_required
def settings_put():
    """Ubah password admin (endpoint settings umum; field AI sudah dihapus)."""
    cfg = load_config()
    data = request.get_json(force=True)

    new_pw = data.get("new_password")
    if new_pw:
        if len(str(new_pw)) < 6:
            return jsonify({"error": store.error("password_too_short")}), 400
        cfg["admin_password_hash"] = _hash_pwd(str(new_pw))

    save_config(cfg)
    return jsonify({"ok": True})


# ===================================================================
# RAG file management
# ===================================================================

@app.get("/api/admin/rag")
@_auth_required
def rag_list():
    return jsonify(rag.list_files())


@app.post("/api/admin/rag")
@_auth_required
def rag_upload():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"error": store.error("no_file")}), 400

    fname = secure_filename(file.filename) or "unnamed"
    ext = os.path.splitext(fname)[1].lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return jsonify({"error": store.error("unsupported_ext", ext=ext or "-")}), 400

    os.makedirs(RAG_DIR, exist_ok=True)
    dest = os.path.join(RAG_DIR, fname)
    if os.path.isfile(dest):
        stem = os.path.splitext(fname)[0]
        i = 1
        while os.path.isfile(os.path.join(RAG_DIR, f"{stem}_{i}{ext}")):
            i += 1
        fname = f"{stem}_{i}{ext}"
        dest = os.path.join(RAG_DIR, fname)

    file.save(dest)
    rag.rebuild()
    return jsonify({"ok": True, "filename": fname})


@app.delete("/api/admin/rag/<filename>")
@_auth_required
def rag_delete(filename):
    if filename != os.path.basename(filename):
        return jsonify({"error": store.error("invalid_filename")}), 400
    path = os.path.join(RAG_DIR, filename)
    if not os.path.isfile(path):
        return jsonify({"error": store.error("file_not_found")}), 404
    os.remove(path)
    rag.rebuild()
    return jsonify({"ok": True})


# ===================================================================
# Run
# ===================================================================

if __name__ == "__main__":
    os.makedirs(RAG_DIR, exist_ok=True)
    rag.rebuild()
    print("\n=== Chatbot ===")
    print("Chat   : http://localhost:5000")
    print("Admin  : http://localhost:5000/admin")
    print("Password default admin: admin123 (segera ubah di tab Akun)")
    print("=================\n")
    app.run(debug=False, host="127.0.0.1", port=5000)
