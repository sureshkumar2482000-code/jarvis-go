"""Short-term + Long-term Local RAG Memory for JARVIS 10.0.

Uses ChromaDB if installed; automatically falls back to a built-in SQLite +
TF-IDF cosine-similarity vector store (data/memory.db) so long-term RAG works
100% locally out of the box on Python 3.14 (including English and Tamil text).
"""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import Counter, deque
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List

from config import DATA_DIR

TOKEN_RE = re.compile(r"[\w\u0B80-\u0BFF]+", re.UNICODE)


def _tokenize(text: str) -> List[str]:
    tokens = [t.lower() for t in TOKEN_RE.findall(text)]
    # Add character 3-grams for Tamil/morphological matching
    grams: List[str] = []
    for tok in tokens:
        grams.append(tok)
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                grams.append(tok[i : i + 3])
    return grams


class MemoryManager:
    def __init__(self, db_path: Path | None = None, short_term_limit: int = 20) -> None:
        self.db_path = db_path or (DATA_DIR / "memory.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.short_term: Deque[Dict[str, str]] = deque(maxlen=short_term_limit)
        self.backend = "sqlite-rag"
        self._chroma_collection = None

        self._init_sqlite()
        self._try_init_chroma()

    def _init_sqlite(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    created_at TEXT NOT NULL,
                    category TEXT NOT NULL,
                    content TEXT NOT NULL,
                    metadata TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _try_init_chroma(self) -> None:
        try:
            import chromadb  # type: ignore

            chroma_dir = DATA_DIR / "chroma"
            chroma_dir.mkdir(parents=True, exist_ok=True)
            client = chromadb.PersistentClient(path=str(chroma_dir))
            self._chroma_collection = client.get_or_create_collection("jarvis_memory")
            self.backend = "chromadb+sqlite"
        except Exception:
            self._chroma_collection = None
            self.backend = "sqlite-rag"

    def add_short_term(self, role: str, content: str) -> None:
        self.short_term.append(
            {
                "role": role,
                "content": content,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        )

    def get_short_term(self, limit: int = 10) -> List[Dict[str, str]]:
        return list(self.short_term)[-limit:]

    def remember(
        self,
        content: str,
        category: str = "general",
        metadata: Dict[str, Any] | None = None,
    ) -> int:
        now = datetime.now(timezone.utc).isoformat()
        meta = metadata or {}
        with sqlite3.connect(self.db_path) as conn:
            cur = conn.execute(
                "INSERT INTO memories (created_at, category, content, metadata) VALUES (?, ?, ?, ?)",
                (now, category, content, json.dumps(meta, ensure_ascii=False)),
            )
            mem_id = int(cur.lastrowid)
            conn.commit()

        if self._chroma_collection is not None:
            try:
                self._chroma_collection.add(
                    ids=[f"mem-{mem_id}"],
                    documents=[content],
                    metadatas=[{"category": category, "created_at": now}],
                )
            except Exception:
                pass
        return mem_id

    def recall(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        if self._chroma_collection is not None:
            try:
                count = self._chroma_collection.count()
                if count > 0:
                    res = self._chroma_collection.query(
                        query_texts=[query], n_results=min(top_k, count)
                    )
                    docs = res.get("documents", [[]])[0]
                    metas = res.get("metadatas", [[]])[0]
                    dists = res.get("distances", [[]])[0]
                    if docs:
                        return [
                            {
                                "content": d,
                                "category": (m or {}).get("category", "general"),
                                "score": round(max(0.0, 1.0 - float(dist)), 4),
                                "backend": "chromadb",
                            }
                            for d, m, dist in zip(docs, metas, dists)
                        ]
            except Exception:
                pass

        # Built-in local TF-IDF cosine similarity RAG over SQLite
        with sqlite3.connect(self.db_path) as conn:
            rows = conn.execute(
                "SELECT id, created_at, category, content, metadata FROM memories"
            ).fetchall()

        if not rows:
            return []

        q_tokens = _tokenize(query)
        if not q_tokens:
            return []
        q_counts = Counter(q_tokens)

        doc_tokens_list = [_tokenize(r[3]) for r in rows]
        n_docs = len(rows)
        df: Counter[str] = Counter()
        for toks in doc_tokens_list:
            for t in set(toks):
                df[t] += 1

        def tfidf_vec(counts: Counter[str]) -> Dict[str, float]:
            vec: Dict[str, float] = {}
            for term, tf in counts.items():
                idf = math.log((1 + n_docs) / (1 + df.get(term, 0))) + 1.0
                vec[term] = (1.0 + math.log(tf)) * idf
            return vec

        q_vec = tfidf_vec(q_counts)
        q_norm = math.sqrt(sum(v * v for v in q_vec.values())) or 1.0

        scored: List[Dict[str, Any]] = []
        for row, d_toks in zip(rows, doc_tokens_list):
            if not d_toks:
                continue
            d_vec = tfidf_vec(Counter(d_toks))
            d_norm = math.sqrt(sum(v * v for v in d_vec.values())) or 1.0
            dot = sum(q_vec[t] * d_vec.get(t, 0.0) for t in q_vec)
            score = dot / (q_norm * d_norm)
            if score > 0:
                scored.append(
                    {
                        "id": row[0],
                        "created_at": row[1],
                        "category": row[2],
                        "content": row[3],
                        "metadata": json.loads(row[4]),
                        "score": round(score, 4),
                        "backend": "sqlite-rag",
                    }
                )

        scored.sort(key=lambda x: x["score"], reverse=True)
        return scored[:top_k]

    def stats(self) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            total = conn.execute("SELECT COUNT(*) FROM memories").fetchone()[0]
        return {
            "backend": self.backend,
            "long_term_count": int(total),
            "short_term_count": len(self.short_term),
            "db_path": str(self.db_path),
        }
