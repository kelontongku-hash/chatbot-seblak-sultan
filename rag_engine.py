"""Mesin RAG ringan: parse file, chunking, scoring TF-IDF, jawaban lokal.

ESENSIAL SAJA — kalimat user & angka tuning dibaca dari data/
lewat data_store.store. Tidak ada string bahasa tampil di file ini.
"""

import math
import os
import re

from data_store import store

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
RAG_DIR = os.path.join(BASE_DIR, "rag")

# ---------------------------------------------------------------------------
# Dataset: selalu lewat data_store (sumber tunggal folder data/)
# ---------------------------------------------------------------------------


def _tokenize(text):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    stopwords = store.stopwords
    return [w for w in words if w not in stopwords and len(w) > 1]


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


def _match_greeting(text):
    words = re.findall(r"[a-z]+", (text or "").lower())
    if not words:
        return None
    max_words = store.get_engine("greeting_max_words", 4)
    if len(words) > max_words:
        return None
    joined = " ".join(words)
    for phrase, reply in store.greeting_phrases:
        if phrase and phrase in joined:
            return reply
    for word in words:
        if word in store.greeting_words:
            return store.greeting_words[word]
    # Toleransi typo 1 huruf untuk kata sapaan (hallo->halo, helo->halo).
    # Hanya untuk kunci >=5 huruf; kunci pendek ('hai','haii','hi','ok')
    # terlalu mudah menjebak kata biasa ('hari' ~ 'haii', 'nya' ~ 'iya').
    # Varian pendek tetap terlayani penuh lewat pencocokan persis di atas.
    for word in words:
        if len(word) < 4:
            continue
        for key, reply in store.greeting_words.items():
            if len(key) >= 5 and abs(len(key) - len(word)) <= 1 and _edit_distance_le1(word, key):
                return reply
    return None


def _render_reply(intent):
    """Render jawaban intent: ganti placeholder {harga:xxx} dari prices.json."""
    reply = intent.get("reply", "")
    if "{harga" not in reply:
        return reply

    def _cat(m):
        cid = m.group(1)
        if cid == "semua":
            return store.all_prices_text()
        text = store.price_table(cid)
        return text or m.group(0)

    return re.sub(r"\{harga:([a-z_]+)\}", _cat, reply)


def score_qa(text):
    """Skor intent-QA terbaik (skor, intent). Dipakai agar AI hanya grounding kuat."""
    t = (text or "").lower()
    words = set(re.findall(r"[a-z0-9]+", t))
    phrase_w = store.get_engine("qa_phrase_weight", 3)
    word_w = store.get_engine("qa_word_weight", 1)
    best = None
    best_score = 0
    best_len = 0
    for intent in store.qa_intents:
        score = 0
        matched_len = 0
        for kw in intent.get("keywords", []):
            kw_l = kw.lower().strip()
            if not kw_l:
                continue
            if " " in kw_l:
                if kw_l in t:
                    score += phrase_w
                    matched_len += len(kw_l)
            elif kw_l in words:
                score += word_w
                matched_len += len(kw_l)
        if score == 0:
            continue
        if score > best_score or (score == best_score and matched_len > best_len):
            best, best_score, best_len = intent, score, matched_len
    return best_score, best


def _match_qa(text, min_score=1):
    best_score, best = score_qa(text)
    if best is not None and best_score >= min_score:
        return _render_reply(best)
    return None


def match_qa(text, min_score=1):
    return _match_qa(text, min_score=min_score)


def match_greeting(text):
    return _match_greeting(text)


def _strip_md_headings(text):
    """Buang baris judul '## ...' dari potongan dokumen untuk ditampilkan.

    Judul tetap dipakai saat indeks pencarian (bahan kata kunci), tapi
    tidak perlu ikut tampil di jawaban pelanggan. Baris pertanyaan yang
    masih ada sisanya dibiarkan utuh.
    """
    lines = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s.startswith("#"):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


# ---------------------------------------------------------------------------
# Parsing file
# ---------------------------------------------------------------------------

def _read_txt(path):
    for encoding in ("utf-8", "latin-1"):
        try:
            with open(path, "r", encoding=encoding) as f:
                return f.read()
        except UnicodeDecodeError:
            continue
    return ""


def _read_pdf(path):
    try:
        from pypdf import PdfReader

        reader = PdfReader(path)
        return "\n\n".join(
            (page.extract_text() or "") for page in reader.pages
        )
    except Exception:
        return ""


def _read_docx(path):
    try:
        import docx

        document = docx.Document(path)
        return "\n\n".join(p.text for p in document.paragraphs if p.text.strip())
    except Exception:
        return ""


def read_file(path):
    """Baca isi file menjadi teks sesuai ekstensinya."""
    ext = os.path.splitext(path)[1].lower()
    if ext in (".txt", ".md"):
        return _read_txt(path)
    if ext == ".pdf":
        return _read_pdf(path)
    if ext == ".docx":
        return _read_docx(path)
    return ""


SUPPORTED_EXTENSIONS = (".txt", ".md", ".pdf", ".docx")


# ---------------------------------------------------------------------------
# Chunking & indeks
# ---------------------------------------------------------------------------

def _split_paragraphs(text, chunk_size=None):
    if chunk_size is None:
        chunk_size = store.get_engine("chunk_size", 500)
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text or "") if p.strip()]
    chunks = []
    for para in paragraphs:
        if len(para) <= chunk_size:
            chunks.append(para)
        else:
            sentences = re.split(r"(?<=[.!?])\s+", para)
            current = ""
            for sentence in sentences:
                if current and len(current) + len(sentence) + 1 > chunk_size:
                    chunks.append(current.strip())
                    current = sentence
                else:
                    current = current + " " + sentence if current else sentence
            if current.strip():
                chunks.append(current.strip())
    return chunks


class RAGEngine:
    """Indeks dokumen di folder rag/ + pencarian TF-IDF."""

    def __init__(self, rag_dir=RAG_DIR):
        self.rag_dir = rag_dir
        self.chunks = []  # daftar {source, text, tokens, tf}
        self.df = {}  # document frequency per kata
        self.rebuild()

    def rebuild(self):
        store.reload()
        self.chunks = []
        self.df = {}
        if not os.path.isdir(self.rag_dir):
            return
        for filename in sorted(os.listdir(self.rag_dir)):
            path = os.path.join(self.rag_dir, filename)
            if not os.path.isfile(path):
                continue
            if not filename.lower().endswith(SUPPORTED_EXTENSIONS):
                continue
            text = read_file(path)
            for chunk_text in _split_paragraphs(text):
                # Judul '## ...' tetap ikut dihitung sebagai kata kunci pencarian,
                # tapi TIDAK ditampilkan sebagai jawaban (mode tanpa AI menampilkan
                # potongan dokumen apa adanya; judul ikut tampil = aneh).
                display = chunk_text
                head, sep, body = chunk_text.partition("\n")
                if sep and head.lstrip().startswith("#"):
                    display = body.strip() or display
                tokens = _tokenize(chunk_text)
                # Judul tanya ('## WiFi password apa?') bisa terpotong jadi
                # kalimat tersendiri oleh pemecah paragraf — chunk tanpa isi
                # body tidak layak jadi jawaban, buang saja.
                if display.lstrip().startswith("#"):
                    continue
                if not tokens or not display:
                    continue
                tf = {}
                for token in tokens:
                    tf[token] = tf.get(token, 0) + 1
                self.chunks.append(
                    {"source": filename, "text": display, "tokens": tokens, "tf": tf}
                )
                for token in set(tokens):
                    self.df[token] = self.df.get(token, 0) + 1

    def list_files(self):
        """Daftar file di folder rag/ dengan jumlah chunk-nya."""
        files = []
        if not os.path.isdir(self.rag_dir):
            return files
        counts = {}
        for chunk in self.chunks:
            counts[chunk["source"]] = counts.get(chunk["source"], 0) + 1
        for filename in sorted(os.listdir(self.rag_dir)):
            path = os.path.join(self.rag_dir, filename)
            if os.path.isfile(path):
                files.append(
                    {
                        "name": filename,
                        "chunks": counts.get(filename, 0),
                        "size": os.path.getsize(path),
                    }
                )
        return files

    def search(self, query, top_k=None):
        if top_k is None:
            top_k = store.get_engine("top_k", 3)
        if not self.chunks:
            return []
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []
        n = len(self.chunks)
        q_tf = {}
        for token in query_tokens:
            q_tf[token] = q_tf.get(token, 0) + 1

        def idf(token):
            df = self.df.get(token, 0)
            if df == 0:
                return 0.0
            return math.log((n + 1) / (df + 0.5))

        results = []
        for idx, chunk in enumerate(self.chunks):
            score = 0.0
            for token, count in q_tf.items():
                if token in chunk["tf"]:
                    score += count * idf(token) * (1 + math.log(chunk["tf"][token]))
            if score > 0:
                results.append((score, idx))
        results.sort(key=lambda x: x[0], reverse=True)
        return [
            {"text": self.chunks[idx]["text"], "source": self.chunks[idx]["source"], "score": score}
            for score, idx in results[:top_k]
        ]

    def answer_local(self, query, min_score=None):
        if min_score is None:
            min_score = store.get_engine("min_score", 1.0)
        greeting = _match_greeting(query)
        if greeting:
            return greeting
        qa_score, qa_intent = score_qa(query)
        hits = self.search(query)
        good = [h for h in hits if h["score"] >= min_score]
        # Prioritas: jawaban qa.json menang bila cocok KUAT (level frasa,
        # skor >= qa_phrase_weight). Skor kecil biasanya cuma satu kata umum
        # ("ya", "kak", "gak") yang nyangkut di keyword intent — jangan
        # biarkan dia membajak potongan dokumen yang justru memuat
        # jawabannya (dulu: "wifi apa ya kak" dijawab intent konfirmasi).
        phrase_w = store.get_engine("qa_phrase_weight", 3)
        if qa_intent is not None and (qa_score >= phrase_w or not good):
            qa = _render_reply(qa_intent)
            if qa:
                # Jawaban qa.json sengaja tidak memuat angka harga (sumber
                # tunggalnya prices.json), jadi sisipkan tabel harga bila
                # pelanggan memang menanyakan harga.
                return store.answer_with_prices(query, qa)
        if not good:
            if not self.chunks:
                return store.responses.get("fallback_no_docs", "")
            return store.responses.get("fallback_no_match", "")
        best = good[0]
        answer = _strip_md_headings(best["text"])
        max_chars = store.get_engine("answer_max_chars", 900)
        extra_max = store.get_engine("answer_extra_max_chars", 300)
        suffix = store.responses.get("truncation_suffix", "...")
        if len(answer) > max_chars:
            answer = answer[:max_chars].rsplit(" ", 1)[0] + suffix
        if len(good) > 1:
            extra = _strip_md_headings(good[1]["text"])
            if len(extra) > extra_max:
                extra = extra[:extra_max].rsplit(" ", 1)[0] + suffix
            answer += "\n\n" + store.responses.get("answer_extra_prefix", "") + extra
        return store.answer_with_prices(query, answer)
