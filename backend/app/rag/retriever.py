"""Hybrid RAG Retriever (BM25 + TF-IDF Dense Cosine Similarity) over Traffic & Safety KB."""

import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from rank_bm25 import BM25Okapi


@dataclass
class RetrievedChunk:
    doc_id: str
    title: str
    content: str
    score: float


class TrafficRAGRetriever:
    """Combines BM25 lexical ranking and cosine vector similarity for grounded citations."""

    def __init__(self, kb_dir: Path | None = None) -> None:
        self.kb_dir = kb_dir or (Path(__file__).resolve().parent / "knowledge_base")
        self.chunks: list[dict[str, str]] = []
        self._bm25: BM25Okapi | None = None
        self._vectors: list[dict[str, float]] = []
        self._idf: dict[str, float] = {}
        self._load_kb()

    def _tokenize(self, text: str) -> list[str]:
        return re.findall(r"[a-z0-9]+", text.lower())

    def _load_kb(self) -> None:
        self.chunks.clear()
        for md_file in sorted(self.kb_dir.glob("*.md")):
            raw = md_file.read_text(encoding="utf-8")
            sections = re.split(r"\n(?=## )", raw)
            for idx, sec in enumerate(sections):
                sec = sec.strip()
                if not sec:
                    continue
                first_line = sec.splitlines()[0].lstrip("# ").strip()
                self.chunks.append({"doc_id": f"{md_file.name}#sec-{idx}", "title": first_line, "content": sec})

        if self.chunks:
            corpus = [self._tokenize(c["content"]) for c in self.chunks]
            self._bm25 = BM25Okapi(corpus)
            # Build TF-IDF vector index for hybrid dense-style cosine scoring
            n_docs = len(corpus)
            df: Counter[str] = Counter()
            for doc in corpus:
                df.update(set(doc))
            self._idf = {term: math.log((n_docs + 1) / (freq + 1)) + 1.0 for term, freq in df.items()}
            self._vectors = [self._to_tfidf(doc) for doc in corpus]

    def _to_tfidf(self, tokens: list[str]) -> dict[str, float]:
        counts = Counter(tokens)
        vec = {t: (c / max(len(tokens), 1)) * self._idf.get(t, 1.0) for t, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def _cosine(self, v1: dict[str, float], v2: dict[str, float]) -> float:
        return sum(val * v2.get(term, 0.0) for term, val in v1.items())

    def query(self, question: str, top_k: int = 3) -> list[RetrievedChunk]:
        if not self.chunks or self._bm25 is None:
            return []
        tokens = self._tokenize(question)
        bm25_scores = self._bm25.get_scores(tokens)
        max_bm25 = max(bm25_scores) if len(bm25_scores) and max(bm25_scores) > 0 else 1.0
        q_vec = self._to_tfidf(tokens)

        hybrid: list[tuple[int, float]] = []
        for idx, b_score in enumerate(bm25_scores):
            cos_score = self._cosine(q_vec, self._vectors[idx])
            combined = 0.6 * (float(b_score) / float(max_bm25)) + 0.4 * cos_score
            hybrid.append((idx, combined))

        ranked = sorted(hybrid, key=lambda x: x[1], reverse=True)[:top_k]
        return [
            RetrievedChunk(
                doc_id=self.chunks[idx]["doc_id"],
                title=self.chunks[idx]["title"],
                content=self.chunks[idx]["content"],
                score=round(score, 3),
            )
            for idx, score in ranked
        ]


_rag_retriever = TrafficRAGRetriever()


def get_rag_retriever() -> TrafficRAGRetriever:
    return _rag_retriever
