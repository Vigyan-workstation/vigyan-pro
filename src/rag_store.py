"""
Sovereign Local RAG Store for Vigyan Pro Desktop.
Single-file SQLite knowledge base at ~/.vigyan/rag.db with 400-token sliding
chunks (64 overlap), optional llama-server /embedding vector search, automatic
offline BM25/TF-IDF lexical fallback (numpy if available, pure Python if not),
and claim groundedness verification.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import pathlib
import re
import sqlite3
import struct
import urllib.error
import urllib.request
from collections import Counter
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

try:
    import numpy as np  # type: ignore

    _HAS_NUMPY = True
except ImportError:
    np = None  # type: ignore
    _HAS_NUMPY = False

DEFAULT_DB_PATH = pathlib.Path.home() / ".vigyan" / "rag.db"
CHUNK_SIZE_TOKENS = 400
CHUNK_OVERLAP_TOKENS = 64

_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "has", "have", "in", "is", "it", "its", "of", "on", "or", "that",
    "the", "this", "to", "was", "were", "will", "with", "can", "could",
    "should", "would", "may", "might", "must", "shall", "not", "no",
    "if", "then", "else", "when", "where", "which", "who", "what", "how",
})


def get_db_path(db_path: Optional[Union[str, pathlib.Path]] = None) -> pathlib.Path:
    """Resolve the SQLite RAG database path, creating parent directories if needed."""
    if db_path is not None:
        resolved = pathlib.Path(db_path).expanduser()
    elif os.environ.get("VIGYAN_RAG_DB"):
        resolved = pathlib.Path(os.environ["VIGYAN_RAG_DB"]).expanduser()
    else:
        resolved = DEFAULT_DB_PATH
    resolved.parent.mkdir(parents=True, exist_ok=True)
    return resolved


def _connect(db_path: Optional[Union[str, pathlib.Path]] = None) -> sqlite3.Connection:
    """Open a WAL-mode SQLite connection and ensure schema exists."""
    path = get_db_path(db_path)
    conn = sqlite3.connect(str(path), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA busy_timeout=5000;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS documents (
            doc_id TEXT PRIMARY KEY,
            filename TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            chunk_count INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            doc_id TEXT NOT NULL,
            filename TEXT NOT NULL,
            chunk_idx INTEGER NOT NULL,
            text TEXT NOT NULL,
            metadata_json TEXT NOT NULL DEFAULT '{}',
            embedding_blob BLOB,
            FOREIGN KEY (doc_id) REFERENCES documents(doc_id) ON DELETE CASCADE
        );

        CREATE INDEX IF NOT EXISTS idx_chunks_doc_id ON chunks(doc_id);
        CREATE INDEX IF NOT EXISTS idx_chunks_filename ON chunks(filename);
        """
    )
    return conn


def _tokenize(text: str) -> List[str]:
    """Tokenize text into lowercase alphanumeric/underscore terms."""
    return re.findall(r"[a-zA-Z0-9_]+", text.lower())


def _chunk_text(
    text: str,
    chunk_size: int = CHUNK_SIZE_TOKENS,
    overlap: int = CHUNK_OVERLAP_TOKENS,
) -> List[str]:
    """Split text into sliding word/token windows with overlap."""
    words = text.split()
    if not words:
        return []
    if len(words) <= chunk_size:
        return [" ".join(words)]

    step = max(1, chunk_size - overlap)
    chunks: List[str] = []
    start = 0
    while start < len(words):
        end = min(len(words), start + chunk_size)
        chunks.append(" ".join(words[start:end]))
        if end >= len(words):
            break
        start += step
    return chunks


def _pack_float16(vec: Sequence[float]) -> bytes:
    """Pack a sequence of floats into little-endian IEEE 754 float16 bytes."""
    if not vec:
        return b""
    if _HAS_NUMPY:
        return np.asarray(vec, dtype=np.float16).tobytes()
    return struct.pack(f"<{len(vec)}e", *(float(x) for x in vec))


def _unpack_float16(blob: Optional[bytes]) -> Optional[List[float]]:
    """Unpack little-endian IEEE 754 float16 bytes into a list of floats."""
    if not blob or len(blob) % 2 != 0:
        return None
    if _HAS_NUMPY:
        return np.frombuffer(blob, dtype=np.float16).astype(np.float32).tolist()
    count = len(blob) // 2
    return list(struct.unpack(f"<{count}e", blob))


def _resolve_embedding_url() -> Optional[str]:
    """Return configured llama-server /embedding URL if available, else None."""
    env_url = os.environ.get("VIGYAN_EMBEDDING_URL", "").strip()
    if env_url:
        return env_url
    try:
        import runtime  # type: ignore

        sup = getattr(runtime, "LLAMA_SUPERVISOR", None)
        if sup is not None and callable(getattr(sup, "is_healthy", None)) and sup.is_healthy():
            host = getattr(sup, "host", "127.0.0.1")
            port = getattr(sup, "port", 8080)
            return f"http://{host}:{port}/embedding"
    except Exception:
        pass
    return None


def _fetch_llama_embedding(text: str, url: Optional[str] = None) -> Optional[List[float]]:
    """Call llama-server /embedding endpoint; return None if unavailable."""
    endpoint = url or _resolve_embedding_url()
    if not endpoint:
        return None
    payload = json.dumps({"content": text}).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        # llama-server returns {"embedding": [...]} or [{"embedding": [[...]]}]
        if isinstance(data, list) and data:
            data = data[0]
        if isinstance(data, dict):
            emb = data.get("embedding")
            if isinstance(emb, list) and emb:
                if isinstance(emb[0], list):
                    emb = emb[0]
                return [float(x) for x in emb]
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None
    return None


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    """Compute cosine similarity using numpy if available, pure Python otherwise."""
    if not a or not b or len(a) != len(b):
        return 0.0
    if _HAS_NUMPY:
        va = np.asarray(a, dtype=np.float32)
        vb = np.asarray(b, dtype=np.float32)
        na = float(np.linalg.norm(va))
        nb = float(np.linalg.norm(vb))
        if na == 0.0 or nb == 0.0:
            return 0.0
        return float(np.dot(va, vb) / (na * nb))

    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def _bm25_scores(
    query_tokens: List[str],
    docs_tokens: List[List[str]],
    k1: float = 1.5,
    b: float = 0.75,
) -> List[float]:
    """Compute Okapi BM25 scores for query_tokens across docs_tokens."""
    n_docs = len(docs_tokens)
    if n_docs == 0 or not query_tokens:
        return [0.0] * n_docs

    doc_lens = [len(dt) for dt in docs_tokens]
    avgdl = sum(doc_lens) / n_docs if n_docs > 0 else 1.0
    if avgdl == 0.0:
        avgdl = 1.0

    # Document frequency for query terms
    unique_q = list(dict.fromkeys(query_tokens))
    df: Dict[str, int] = {term: 0 for term in unique_q}
    tfs: List[Counter] = []
    for dt in docs_tokens:
        c = Counter(dt)
        tfs.append(c)
        for term in unique_q:
            if c.get(term, 0) > 0:
                df[term] += 1

    idf: Dict[str, float] = {}
    for term in unique_q:
        # Standard BM25+ / Lucene-safe smooth IDF so single-doc corpus still scores > 0
        idf[term] = math.log(1.0 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))

    scores: List[float] = []
    for idx, c in enumerate(tfs):
        dl = doc_lens[idx]
        score = 0.0
        for term in query_tokens:
            tf = c.get(term, 0)
            if tf == 0:
                continue
            denom = tf + k1 * (1.0 - b + b * (dl / avgdl))
            score += idf[term] * ((tf * (k1 + 1.0)) / denom)
        scores.append(score)
    return scores


def index_document(
    filename: str,
    text: str,
    metadata: Optional[Dict[str, Any]] = None,
    db_path: Optional[Union[str, pathlib.Path]] = None,
) -> Dict[str, Any]:
    """Chunk text (400 tokens, 64 overlap), embed if available, and store in SQLite."""
    clean_text = (text or "").strip()
    doc_id = hashlib.sha256(filename.encode("utf-8")).hexdigest()[:16]
    meta_dict = metadata if isinstance(metadata, dict) else {}
    meta_json = json.dumps(meta_dict, ensure_ascii=False)
    chunks = _chunk_text(clean_text, CHUNK_SIZE_TOKENS, CHUNK_OVERLAP_TOKENS)

    if not chunks:
        return {
            "success": False,
            "doc_id": doc_id,
            "filename": filename,
            "chunk_count": 0,
            "embedding_mode": "none",
            "error": "Empty text",
        }

    emb_url = _resolve_embedding_url()
    embeddings: List[Optional[bytes]] = []
    used_vector = False

    for chunk in chunks:
        vec = _fetch_llama_embedding(chunk, url=emb_url) if emb_url else None
        if vec is not None:
            used_vector = True
            embeddings.append(_pack_float16(vec))
        else:
            embeddings.append(None)

    now_iso = datetime.now(timezone.utc).isoformat()
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM documents WHERE doc_id = ?", (doc_id,))
        conn.execute(
            """
            INSERT INTO documents (doc_id, filename, metadata_json, chunk_count, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (doc_id, filename, meta_json, len(chunks), now_iso),
        )
        conn.executemany(
            """
            INSERT INTO chunks (doc_id, filename, chunk_idx, text, metadata_json, embedding_blob)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            [
                (doc_id, filename, idx, chunk_text, meta_json, embeddings[idx])
                for idx, chunk_text in enumerate(chunks)
            ],
        )
        conn.commit()

    return {
        "success": True,
        "doc_id": doc_id,
        "filename": filename,
        "chunk_count": len(chunks),
        "embedding_mode": "llama-server" if used_vector else "bm25-lexical",
    }


def list_documents(
    db_path: Optional[Union[str, pathlib.Path]] = None,
) -> List[Dict[str, Any]]:
    """List all indexed documents in the SQLite RAG store."""
    resolved = get_db_path(db_path)
    if not resolved.exists():
        return []
    with _connect(resolved) as conn:
        rows = conn.execute(
            """
            SELECT doc_id, filename, metadata_json, chunk_count, created_at
            FROM documents
            ORDER BY created_at DESC
            """
        ).fetchall()
    docs: List[Dict[str, Any]] = []
    for row in rows:
        try:
            meta = json.loads(row["metadata_json"] or "{}")
        except json.JSONDecodeError:
            meta = {}
        docs.append(
            {
                "doc_id": row["doc_id"],
                "filename": row["filename"],
                "chunk_count": int(row["chunk_count"]),
                "metadata": meta,
                "created_at": row["created_at"],
            }
        )
    return docs


def search_chunks(
    query: str,
    top_k: int = 5,
    db_path: Optional[Union[str, pathlib.Path]] = None,
) -> List[Dict[str, Any]]:
    """Search indexed chunks using vector similarity (if available) + BM25 fallback."""
    clean_query = (query or "").strip()
    if not clean_query or top_k <= 0:
        return []

    resolved = get_db_path(db_path)
    if not resolved.exists():
        return []

    with _connect(resolved) as conn:
        rows = conn.execute(
            """
            SELECT doc_id, filename, chunk_idx, text, metadata_json, embedding_blob
            FROM chunks
            """
        ).fetchall()

    if not rows:
        return []

    query_tokens = _tokenize(clean_query)
    docs_tokens = [_tokenize(row["text"]) for row in rows]
    bm25 = _bm25_scores(query_tokens, docs_tokens)

    # Normalize BM25 scores to [0, 1] when non-zero for clean blending
    max_bm25 = max(bm25) if bm25 else 0.0

    # Try vector query embedding only if at least one stored chunk has an embedding_blob
    has_any_blob = any(row["embedding_blob"] is not None for row in rows)
    query_vec = _fetch_llama_embedding(clean_query) if has_any_blob else None

    scored: List[Tuple[float, sqlite3.Row]] = []
    for idx, row in enumerate(rows):
        lex_score = (bm25[idx] / max_bm25) if max_bm25 > 0.0 else 0.0
        vec_score = 0.0
        if query_vec is not None and row["embedding_blob"] is not None:
            chunk_vec = _unpack_float16(row["embedding_blob"])
            if chunk_vec is not None and len(chunk_vec) == len(query_vec):
                vec_score = max(0.0, _cosine_similarity(query_vec, chunk_vec))

        if query_vec is not None and row["embedding_blob"] is not None:
            final_score = 0.7 * vec_score + 0.3 * lex_score
        else:
            final_score = bm25[idx]

        scored.append((final_score, row))

    scored.sort(key=lambda item: item[0], reverse=True)

    results: List[Dict[str, Any]] = []
    for score, row in scored[:top_k]:
        if score <= 0.0 and max_bm25 > 0.0:
            continue
        try:
            meta = json.loads(row["metadata_json"] or "{}")
        except json.JSONDecodeError:
            meta = {}
        results.append(
            {
                "doc_id": row["doc_id"],
                "filename": row["filename"],
                "chunk_idx": int(row["chunk_idx"]),
                "text": row["text"],
                "score": round(float(score), 6),
                "metadata": meta,
            }
        )
    return results


def verify_claims(
    answer_text: str,
    retrieved_chunks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Check answer sentences against retrieved chunks and compute groundedness."""
    clean_answer = (answer_text or "").strip()
    if not clean_answer:
        return {
            "groundedness": 0.0,
            "score": 0.0,
            "verified_sources": [],
            "total_claims": 0,
            "supported_claims": 0,
        }

    # Split into sentence-like claims
    raw_sentences = re.split(r"(?<=[.!?])\s+|\n+", clean_answer)
    claims = [s.strip() for s in raw_sentences if len(_tokenize(s)) >= 3]
    if not claims:
        claims = [clean_answer]

    if not retrieved_chunks:
        return {
            "groundedness": 0.0,
            "score": 0.0,
            "verified_sources": [],
            "total_claims": len(claims),
            "supported_claims": 0,
        }

    chunk_token_sets = [
        set(_tokenize(str(c.get("text", "")))) - _STOPWORDS
        for c in retrieved_chunks
    ]

    supported_count = 0
    verified_map: Dict[Tuple[str, int], Dict[str, Any]] = {}

    for claim in claims:
        c_tokens = set(_tokenize(claim)) - _STOPWORDS
        if not c_tokens:
            c_tokens = set(_tokenize(claim))
        if not c_tokens:
            continue

        best_ratio = 0.0
        best_chunk: Optional[Dict[str, Any]] = None
        for idx, chunk_tokens in enumerate(chunk_token_sets):
            if not chunk_tokens:
                continue
            overlap = len(c_tokens & chunk_tokens)
            ratio = overlap / len(c_tokens)
            if ratio > best_ratio:
                best_ratio = ratio
                best_chunk = retrieved_chunks[idx]

        if best_chunk is not None and best_ratio >= 0.25:
            supported_count += 1
            fname = str(best_chunk.get("filename", "unknown"))
            cidx = int(best_chunk.get("chunk_idx", 0))
            key = (fname, cidx)
            if key not in verified_map:
                verified_map[key] = {
                    "filename": fname,
                    "chunk_idx": cidx,
                    "score": round(float(best_ratio), 4),
                }

    total_claims = len(claims)
    groundedness = round(supported_count / total_claims, 4) if total_claims > 0 else 0.0
    verified_sources = sorted(
        verified_map.values(),
        key=lambda item: item["score"],
        reverse=True,
    )

    return {
        "groundedness": groundedness,
        "score": groundedness,
        "verified_sources": verified_sources,
        "total_claims": total_claims,
        "supported_claims": supported_count,
    }
