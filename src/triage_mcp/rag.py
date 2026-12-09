"""Small local retriever over SBC chunks. Swap for Azure AI Search behind the same interface."""
from __future__ import annotations

import re
from dataclasses import dataclass

_STOP = {"the", "a", "an", "is", "are", "my", "do", "does", "i", "to", "of", "and", "for", "in", "it", "what", "how", "me", "if", "can", "this", "that", "on"}


@dataclass
class Chunk:
    doc: str
    page: int
    text: str


def _terms(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in _STOP}


class LocalRetriever:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks

    def search(self, query: str, min_score: float, top_k: int = 3) -> dict:
        q = _terms(query)
        scored = []
        for c in self.chunks:
            t = _terms(c.text)
            score = len(q & t) / len(q) if q else 0.0
            scored.append((score, c))
        scored.sort(key=lambda x: -x[0])
        hits = [{"doc": c.doc, "page": c.page, "snippet": c.text, "score": round(s, 3)}
                for s, c in scored[:top_k] if s > 0]
        answerable = bool(hits) and hits[0]["score"] >= min_score
        return {"answerable": answerable, "results": hits if answerable else []}
