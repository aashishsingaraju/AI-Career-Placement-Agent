"""FAISS-backed semantic search.

Embeddings come from Gemini when available; otherwise a local hashing
embedder (bag of words + bigrams) is used so search still works offline.
If ``faiss`` cannot be imported, a NumPy cosine-similarity search is used.
"""
from __future__ import annotations

import hashlib
import logging
import re
from typing import Any

import numpy as np

from .llm import llm

log = logging.getLogger(__name__)

try:
    import faiss  # type: ignore

    HAS_FAISS = True
except Exception:  # pragma: no cover - depends on platform wheels
    faiss = None
    HAS_FAISS = False
    log.warning("faiss not installed - falling back to NumPy similarity search")

VECTOR_BACKEND = "faiss" if HAS_FAISS else "numpy"

_TOKEN = re.compile(r"[a-z0-9+#.]+")
_STOP = {
    "the", "and", "for", "with", "you", "our", "are", "will", "have", "this", "that",
    "from", "your", "into", "who", "can", "able", "work", "team", "using", "use",
    "of", "to", "in", "a", "an", "on", "or", "is", "be", "as", "at", "by", "we",
}


def hash_embed(texts: list[str], dim: int = 1024) -> np.ndarray:
    """Deterministic signed feature-hashing embedding (offline fallback)."""
    matrix = np.zeros((len(texts), dim), dtype="float32")
    for row, text in enumerate(texts):
        tokens = [t.strip(".") for t in _TOKEN.findall(text.lower())]
        tokens = [t for t in tokens if t and t not in _STOP]
        features = tokens + [f"{a}_{b}" for a, b in zip(tokens, tokens[1:])]
        for feat in features:
            h = int(hashlib.md5(feat.encode()).hexdigest(), 16)
            matrix[row, h % dim] += 1.0 if (h >> 64) & 1 else -1.0
    return np.sign(matrix) * np.log1p(np.abs(matrix))


def _normalize(matrix: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (matrix / norms).astype("float32")


class VectorStore:
    def __init__(self, use_llm_embeddings: bool = True) -> None:
        self.use_llm = use_llm_embeddings
        self.texts: list[str] = []
        self.payloads: list[Any] = []
        self.mode = "empty"
        self.index = None
        self.matrix: np.ndarray | None = None

    def build(self, texts: list[str], payloads: list[Any]) -> "VectorStore":
        self.texts, self.payloads = list(texts), list(payloads)
        if not self.texts:
            return self
        vectors = None
        if self.use_llm and llm.available:
            emb = llm.embed(self.texts)
            if emb:
                vectors = np.array(emb, dtype="float32")
                self.mode = "gemini"
        if vectors is None:
            vectors = hash_embed(self.texts)
            self.mode = "hashing"
        self._index(_normalize(vectors))
        return self

    def _index(self, matrix: np.ndarray) -> None:
        self.matrix = matrix
        if HAS_FAISS:
            self.index = faiss.IndexFlatIP(matrix.shape[1])
            self.index.add(matrix)

    def _embed_query(self, query: str) -> np.ndarray:
        if self.mode == "gemini":
            emb = llm.embed([query])
            if emb:
                return np.array(emb, dtype="float32")
            # Keep the query and corpus in the same vector space.
            self._index(_normalize(hash_embed(self.texts)))
            self.mode = "hashing"
        return hash_embed([query])

    def search(self, query: str, k: int = 10) -> list[tuple[Any, float]]:
        if not self.texts:
            return []
        k = min(k, len(self.texts))
        q = _normalize(self._embed_query(query))
        if HAS_FAISS and self.index is not None:
            scores, ids = self.index.search(q, k)
            return [(self.payloads[i], float(s)) for s, i in zip(scores[0], ids[0]) if i >= 0]
        sims = self.matrix @ q[0]
        order = np.argsort(-sims)[:k]
        return [(self.payloads[i], float(sims[i])) for i in order]
