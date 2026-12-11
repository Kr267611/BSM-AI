"""Company documents in Postgres: chunks with full-text (tsvector) and pgvector embeddings.

Search is hybrid: keyword hits and meaning hits are merged with reciprocal
rank fusion, so exact words ("₹5 lakh", "LR") and paraphrases ("kitne tak
bina approval kharid sakte hain") both find the right paragraph. Without an
embedding key it is keyword-only.
"""

import hashlib
import logging
import re
import time

from . import db, embeddings
from .config import DOCS_DIR

log = logging.getLogger("bsm.rag")

SCHEMA = f"""
CREATE EXTENSION IF NOT EXISTS vector;
CREATE TABLE IF NOT EXISTS doc_files (file TEXT PRIMARY KEY, title TEXT, content_hash TEXT,
    updated_at DOUBLE PRECISION);
CREATE TABLE IF NOT EXISTS doc_chunks (
    id BIGSERIAL PRIMARY KEY,
    file TEXT REFERENCES doc_files(file) ON DELETE CASCADE,
    source TEXT, section TEXT, text TEXT,
    tsv tsvector GENERATED ALWAYS AS
        (to_tsvector('simple', coalesce(source, '') || ' ' || coalesce(section, '') || ' ' || text)) STORED,
    embedding vector({embeddings.DIM}),
    embed_model TEXT);
CREATE INDEX IF NOT EXISTS doc_chunks_tsv_idx ON doc_chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS doc_chunks_vec_idx ON doc_chunks USING hnsw (embedding vector_cosine_ops);
"""

RRF_K = 60
TOP = 5


CHUNKER_VERSION = "2"  # bump to re-chunk every file


def _chunks(text: str, fallback_title: str) -> tuple[str, list[dict]]:
    """One chunk per paragraph, tagged with the nearest '#' title and '##' section."""
    title, section, out, para = fallback_title, "", [], []

    def flush():
        if para:
            out.append({"section": section, "text": "\n".join(para)})
            para.clear()

    for line in text.replace("\r\n", "\n").split("\n"):
        s = line.strip()
        if s.startswith("# "):
            flush()
            title = s[2:].strip()
        elif s.startswith("## "):
            flush()
            section = s[3:].strip()
        elif not s:
            flush()
        else:
            para.append(s)
    flush()
    return title, out


def init() -> None:
    """Create tables and load new or changed files from DOCS_DIR (fast; no network)."""
    with db.connection() as con:
        con.execute(SCHEMA)
        known = {r["file"]: r["content_hash"] for r in con.execute("SELECT file, content_hash FROM doc_files")}
        present = set()
        for path in sorted(DOCS_DIR.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            h = hashlib.sha256((CHUNKER_VERSION + text).encode()).hexdigest()
            present.add(path.name)
            if known.get(path.name) == h:
                continue
            title, chunks = _chunks(text, path.stem)
            con.execute("DELETE FROM doc_files WHERE file = %s", (path.name,))
            con.execute("INSERT INTO doc_files VALUES (%s, %s, %s, %s)", (path.name, title, h, time.time()))
            con.cursor().executemany(
                "INSERT INTO doc_chunks (file, source, section, text) VALUES (%s, %s, %s, %s)",
                [(path.name, title, c["section"], c["text"]) for c in chunks])
        for gone in set(known) - present:
            con.execute("DELETE FROM doc_files WHERE file = %s", (gone,))


def embed_missing() -> int:
    """Embed chunks that have no vector for the current model. Returns how many were embedded."""
    model = embeddings.model_id()
    if not model:
        return 0
    todo = db.rows("SELECT id, source, section, text FROM doc_chunks "
                   "WHERE embedding IS NULL OR embed_model IS DISTINCT FROM %s ORDER BY id", (model,))
    if not todo:
        return 0
    vectors = embeddings.embed([f"{r['source']} / {r['section']}\n{r['text']}" for r in todo], "document")
    with db.connection() as con:
        con.cursor().executemany(
            "UPDATE doc_chunks SET embedding = %s::vector, embed_model = %s WHERE id = %s",
            [(embeddings.to_pg(v), model, r["id"]) for r, v in zip(todo, vectors)])
    return len(todo)


def _tsquery(query: str) -> str:
    terms = [t for t in re.findall(r"[0-9a-zऀ-ॿ]+", query.lower()) if len(t) > 1]
    # prefix match on longer words: "approval" also finds "approvals"
    return " | ".join(f"{t}:*" if len(t) >= 4 else t for t in dict.fromkeys(terms))


def search(query: str) -> dict:
    ranked: dict[int, float] = {}
    how: dict[int, set] = {}

    tsq = _tsquery(query)
    if tsq:
        hits = db.rows("SELECT id FROM doc_chunks, to_tsquery('simple', %s) q WHERE tsv @@ q "
                       "ORDER BY ts_rank(tsv, q) DESC LIMIT 10", (tsq,))
        for rank, r in enumerate(hits):
            ranked[r["id"]] = ranked.get(r["id"], 0) + 1 / (RRF_K + rank + 1)
            how.setdefault(r["id"], set()).add("keyword")

    mode = "keyword"
    model = embeddings.model_id()
    if model and db.rows("SELECT 1 FROM doc_chunks WHERE embed_model = %s LIMIT 1", (model,)):
        try:
            qv = embeddings.to_pg(embeddings.embed([query], "query")[0])
            hits = db.rows("SELECT id FROM doc_chunks WHERE embed_model = %s "
                           "ORDER BY embedding <=> %s::vector LIMIT 10", (model, qv))
            for rank, r in enumerate(hits):
                ranked[r["id"]] = ranked.get(r["id"], 0) + 1 / (RRF_K + rank + 1)
                how.setdefault(r["id"], set()).add("meaning")
            mode = "hybrid"
        except embeddings.EmbeddingError as e:
            log.warning("Vector search skip: %s", e)

    top = sorted(ranked, key=lambda i: -ranked[i])[:TOP]
    if not top:
        return {"query": query, "mode": mode, "results": []}
    details = {r["id"]: r for r in db.rows(
        "SELECT id, source, file, section, text FROM doc_chunks WHERE id = ANY(%s)", (top,))}
    results = [{"source": details[i]["source"], "file": details[i]["file"], "section": details[i]["section"],
                "text": details[i]["text"], "match": " + ".join(sorted(how[i]))} for i in top if i in details]
    return {"query": query, "mode": mode, "results": results}
