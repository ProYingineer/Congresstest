"""Multi-label topic tagging of SUBSTANTIVE paragraphs (SPEC §5.3) and the
normalized Shannon entropy H' = −Σ p_i ln p_i / ln N.

Two interchangeable backends:
  * LexiconTagger   keyword hits from rules/topics.yaml (default, no ML deps)
  * EmbeddingTagger cosine similarity between the paragraph embedding and a
                    prototype embedding of each category description
                    (EMBED_MODEL, e.g. BAAI/bge-m3 → 1024-d, matches VECTOR(1024))
A paragraph gets its best tag, plus the runner-up if it scores ≥ 80% of the best.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from typing import Sequence

from .. import rules

SECOND_TAG_RATIO = 0.8


@lru_cache
def categories() -> dict[str, dict]:
    return rules.load("topics")["categories"]


def _top_tags(scores: dict[str, float], min_score: float) -> list[str]:
    ranked = sorted(((s, t) for t, s in scores.items() if s >= min_score), reverse=True)
    if not ranked:
        return []
    tags = [ranked[0][1]]
    if len(ranked) > 1 and ranked[1][0] >= SECOND_TAG_RATIO * ranked[0][0]:
        tags.append(ranked[1][1])
    return tags


class LexiconTagger:
    def __init__(self):
        self._pats = {name: re.compile("|".join(map(re.escape, sorted(c["keywords"], key=len, reverse=True))))
                      for name, c in categories().items()}

    def scores(self, text: str) -> dict[str, float]:
        return {name: float(len(p.findall(text))) for name, p in self._pats.items()}

    def tag(self, text: str, embedding=None) -> list[str]:
        return _top_tags(self.scores(text), min_score=1.0)


class EmbeddingTagger:
    """Uses sentence-transformers; install with `pip install .[embed]`."""

    def __init__(self, model_name: str, min_similarity: float = 0.35):
        from sentence_transformers import SentenceTransformer  # optional dependency
        self.model = SentenceTransformer(model_name)
        self.min_similarity = min_similarity
        names = list(categories())
        protos = self.model.encode([f"{n}：{categories()[n]['description']}" for n in names],
                                   normalize_embeddings=True)
        self._protos = dict(zip(names, protos))

    def embed(self, texts: Sequence[str]):
        return self.model.encode(list(texts), normalize_embeddings=True, batch_size=32)

    def tag(self, text: str, embedding=None) -> list[str]:
        import numpy as np
        e = embedding if embedding is not None else self.embed([text])[0]
        scores = {n: float(np.dot(e, p)) for n, p in self._protos.items()}
        return _top_tags(scores, self.min_similarity)


def normalized_entropy(weights: dict[str, float], n_categories: int | None = None) -> float | None:
    """H' in [0, 1]. `weights` = characters per category (already split across
    multi-tag paragraphs). Mirrors the SQL in db/metrics/030_metrics_snapshot.sql."""
    n = n_categories or len(categories())
    total = sum(w for w in weights.values() if w > 0)
    if total <= 0 or n < 2:
        return None
    h = -sum((w / total) * math.log(w / total) for w in weights.values() if w > 0)
    return h / math.log(n)


@lru_cache
def _long_term_pattern() -> re.Pattern:
    words = [w for ws in rules.load("long_term")["issues"].values() for w in ws]
    return re.compile("|".join(map(re.escape, sorted(words, key=len, reverse=True))))


def is_long_term(text: str) -> bool:
    return bool(_long_term_pattern().search(text))
