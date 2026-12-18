"""Small local retriever over SBC chunks. Swap for Azure AI Search behind the same interface.

Scoring is the share of the question's meaning that one chunk covers: each question word is weighted by how
rare it is in the searched documents (a word nowhere in them counts the most), after stemming and expanding
common abbreviations. A chunk that only shares everyday words with the question scores low, so a question
about something the documents never mention is reported as unanswerable instead of matched to the wrong page."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

# Words every member email contains, plus words that say "covered" without saying what is covered.
_STOP = {"the", "a", "an", "is", "are", "was", "be", "am", "my", "your", "our", "we", "you", "i", "me", "do", "does",
         "did", "to", "of", "and", "or", "for", "in", "it", "what", "how", "if", "can", "could", "would", "should",
         "will", "this", "that", "on", "at", "by", "from", "with", "about", "any", "there", "have", "has", "not", "no",
         "so", "but", "as", "which", "who", "when", "where", "why", "please", "get", "need", "want", "much", "most",
         "pay", "plan", "member", "cover", "cost", "insurance", "also", "hi", "hello", "thanks", "thank"}
_ABBREVIATIONS = {"pt": "physical therapy", "er": "emergency room", "pcp": "primary care", "oop": "out of pocket",
                  "rx": "prescription", "ot": "occupational therapy", "mri": "magnetic resonance imaging"}


@dataclass
class Chunk:
    doc: str
    page: int
    text: str


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 5 and w.endswith("sses"):
        return w[:-2]
    for suffix in ("ing", "age", "ed"):
        if len(w) > len(suffix) + 3 and w.endswith(suffix):
            return w[:-len(suffix)]
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def _terms(s: str) -> set[str]:
    words = []
    for w in re.findall(r"[a-z0-9]+", s.lower()):
        words += _ABBREVIATIONS.get(w, w).split()
    return {_stem(w) for w in words if w not in _STOP} - _STOP


class LocalRetriever:
    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks

    def chunks_for(self, docs) -> list[Chunk]:
        """The chunks of the given documents; None means all of them."""
        return self.chunks if docs is None else [c for c in self.chunks if c.doc in docs]

    def search(self, query: str, min_score: float, top_k: int = 3, docs=None) -> dict:
        """`docs`: only search these document names (None = all). A document outside it is never returned."""
        chunks = self.chunks_for(docs)
        q = _terms(query)
        if not q or not chunks:
            return {"answerable": False, "results": []}
        sets = [_terms(c.text) for c in chunks]
        n = len(chunks)
        idf = {t: math.log((n + 1) / (sum(t in s for s in sets) + 0.5)) for t in q}
        total = sum(idf.values())
        scored = sorted(((sum(idf[t] for t in q & s) / total, c) for s, c in zip(sets, chunks, strict=True)),
                        key=lambda x: -x[0])
        hits = [{"doc": c.doc, "page": c.page, "snippet": c.text, "score": round(s, 3)}
                for s, c in scored[:top_k] if s > 0]
        answerable = bool(hits) and hits[0]["score"] >= min_score
        return {"answerable": answerable, "results": hits if answerable else []}
