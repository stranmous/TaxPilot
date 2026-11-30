from __future__ import annotations

import json
import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

logger = logging.getLogger(__name__)

import numpy as np
from fastembed import TextEmbedding
from pydantic import BaseModel
from rank_bm25 import BM25Okapi

from app.core.config import get_settings

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}|\d+[a-z]*", re.I)
_SECTION_MENTION_RE = re.compile(
    r"\b(?:sec(?:tion)?|u/s|§)\s*[-.:]?\s*(\d{1,3}[a-z]{0,2})\b|\b(154[ab]|165ab|182a|231ab|236y|4ab|7b|100ba)\b",
    re.I,
)


class RetrievedChunk(BaseModel):
    chunk_id: str
    section_number: str
    citation_tag: str
    title: str
    source_doc: str
    excerpt: str
    score: float
    bm25_rank: int | None = None
    dense_rank: int | None = None


def _tokenize(text: str) -> list[str]:
    return [tok.lower() for tok in _TOKEN_RE.findall(text)]


class _CorpusIndex:
    def __init__(self, corpus_dir: Path) -> None:
        corpus_json = corpus_dir / "fbr_statutory_corpus.json"
        emb_npy = corpus_dir / "fbr_embeddings.npy"
        if not corpus_json.exists() or not emb_npy.exists():
            raise FileNotFoundError(
                f"RAG corpus artifacts missing in {corpus_dir}. Run ml/rag/build_corpus.py first."
            )
        data = json.loads(corpus_json.read_text(encoding="utf-8"))
        self.embedding_model_name: str = str(data["embedding_model"])
        self.chunks: list[dict[str, Any]] = list(data["chunks"])
        self.embeddings: np.ndarray = np.load(emb_npy).astype(np.float32)

        tokenized = [
            _tokenize(f"{c['section_number']} {c['title']} {c['text']}")
            for c in self.chunks
        ]
        self.bm25 = BM25Okapi(tokenized)
        self._embedder: TextEmbedding | None = None

    @property
    def embedder(self) -> TextEmbedding:
        if self._embedder is None:
            self._embedder = TextEmbedding(model_name=self.embedding_model_name)
        return self._embedder

    def embed_query(self, query: str) -> np.ndarray:
        vec = np.asarray(list(self.embedder.embed([query]))[0], dtype=np.float32)
        norm = float(np.linalg.norm(vec))
        return vec / max(norm, 1e-8)


@lru_cache(maxsize=4)
def _load_index_for_dir(corpus_dir_str: str) -> _CorpusIndex:
    return _CorpusIndex(Path(corpus_dir_str))


def _extract_section_mentions(query: str) -> set[str]:
    found: set[str] = set()
    for m in _SECTION_MENTION_RE.finditer(query):
        val = (m.group(1) or m.group(2) or "").strip().lower()
        if val:
            found.add(val)
    return found


def retrieve_chunks(
    query: str,
    *,
    top_k: int = 5,
    mode: Literal["hybrid", "bm25", "dense"] = "hybrid",
    corpus_dir: Path | None = None,
) -> list[RetrievedChunk]:
    """Retrieves FBR statutory chunks using BM25 + fastembed cosine + RRF + section-anchor boost."""
    target_dir = (corpus_dir or get_settings().rag_corpus_path).resolve()
    idx = _load_index_for_dir(str(target_dir))
    n = len(idx.chunks)
    if n == 0:
        return []

    q_toks = _tokenize(query)
    bm25_scores = idx.bm25.get_scores(q_toks) if q_toks else np.zeros(n, dtype=float)
    bm25_order = np.argsort(-bm25_scores)
    bm25_rank_map = {int(doc_i): rank + 1 for rank, doc_i in enumerate(bm25_order)}

    if mode in ("hybrid", "dense"):
        q_vec = idx.embed_query(query)
        dense_scores = idx.embeddings @ q_vec
        dense_order = np.argsort(-dense_scores)
        dense_rank_map = {int(doc_i): rank + 1 for rank, doc_i in enumerate(dense_order)}
    else:
        dense_scores = np.zeros(n, dtype=float)
        dense_order = bm25_order
        dense_rank_map = {}

    if mode == "bm25":
        chosen = list(bm25_order[:top_k])
        final_scores = {int(i): float(bm25_scores[int(i)]) for i in chosen}
    elif mode == "dense":
        chosen = list(dense_order[:top_k])
        final_scores = {int(i): float(dense_scores[int(i)]) for i in chosen}
    else:
        mentions = _extract_section_mentions(query)
        rrf_k = 60.0
        scored: list[tuple[float, int]] = []
        for i in range(n):
            score = (1.0 / (rrf_k + bm25_rank_map[i])) + (1.0 / (rrf_k + dense_rank_map[i]))
            sec_low = str(idx.chunks[i]["section_number"]).lower()
            if any(sec_low == m or m in sec_low.split() for m in mentions):
                score += 0.025
            scored.append((score, i))
        scored.sort(key=lambda x: x[0], reverse=True)
        chosen = [i for _, i in scored[:top_k]]
        final_scores = {i: sc for sc, i in scored[:top_k]}

    results: list[RetrievedChunk] = []
    for doc_i in chosen:
        c = idx.chunks[int(doc_i)]
        results.append(
            RetrievedChunk(
                chunk_id=str(c["chunk_id"]),
                section_number=str(c["section_number"]),
                citation_tag=str(c["citation_tag"]),
                title=str(c["title"]),
                source_doc=str(c["source_doc"]),
                excerpt=str(c["text"]),
                score=round(float(final_scores[int(doc_i)]), 5),
                bm25_rank=bm25_rank_map.get(int(doc_i)),
                dense_rank=dense_rank_map.get(int(doc_i)),
            )
        )
    return results


def warm_retriever_cache(corpus_dir: Path | None = None) -> bool:
    """Pre-loads the BM25 corpus and fastembed ONNX embedder so the first Copilot query is sub-second."""
    try:
        target_dir = (corpus_dir or get_settings().rag_corpus_path).resolve()
        idx = _load_index_for_dir(str(target_dir))
        _ = idx.embedder
        return True
    except Exception as exc:
        logger.warning("RAG retriever warmup skipped: %s", exc)
        return False
