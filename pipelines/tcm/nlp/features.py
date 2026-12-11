"""Track A — objective corpus features and the rule-based label (SPEC §5.2).

Features (all published in speech_segments.features):
  citations        law articles, law names, money amounts, percentages, years, counts
  citation_count   sum of the above
  deadline_terms   "一個月內", "書面報告", "期程" …
  request_terms    "請…提出/說明/檢討", "要求", "建議" …
  question_terms   "請問", "是否", "為什麼" …
  ttr              type/token ratio over CJK character bigrams (lexical diversity;
                   bigrams avoid a word-segmentation dependency; CKIP tokens are a
                   drop-in replacement in char_bigram_ttr)
  density          citation_count per 100 characters
Label:
  PROCEDURAL   cleaned text < min_content_chars, or procedural share > threshold
  SUBSTANTIVE  citations ≥ min AND density ≥ min_density_with_ask
               AND (request or question or deadline)
               OR density ≥ substantive_density_per_100_chars
  RHETORIC     otherwise
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from functools import lru_cache

from .. import rules

SUBSTANTIVE, RHETORIC, PROCEDURAL = "SUBSTANTIVE", "RHETORIC", "PROCEDURAL"


@lru_cache
def _cfg():
    f = rules.load("features")
    p = rules.load("procedural")
    return {
        "citations": {k: re.compile(v) for k, v in f["citation_patterns"].items()},
        "deadline": [re.compile(x) for x in f["deadline_terms"]],
        "request": [re.compile(x) for x in f["request_terms"]],
        "question": [re.compile(x) for x in f["question_terms"]],
        "min_cit": int(f["substantive_min_citations"]),
        "density": float(f["substantive_density_per_100_chars"]),
        "ask_density": float(f["substantive_min_density_with_ask"]),
        "proc_share": float(p["procedural_share_threshold"]),
        "min_chars": int(p["min_content_chars"]),
    }


@dataclass
class Features:
    chars: int
    citations: dict
    citation_count: int
    deadline_terms: int
    request_terms: int
    question_terms: int
    ttr: float
    density: float
    procedural_share: float

    def as_dict(self) -> dict:
        return asdict(self)


def _count(patterns, text: str) -> int:
    return sum(len(p.findall(text)) for p in patterns)


def char_bigram_ttr(text: str) -> float:
    cjk = re.sub(r"[^一-鿿]", "", text)
    grams = [cjk[i:i + 2] for i in range(len(cjk) - 1)]
    return round(len(set(grams)) / len(grams), 4) if grams else 0.0


def extract(text: str, procedural_chars: int = 0) -> Features:
    c = _cfg()
    cits = {k: len(p.findall(text)) for k, p in c["citations"].items()}
    n = len(text)
    total = n + procedural_chars
    cit = sum(cits.values())
    return Features(
        chars=n,
        citations=cits,
        citation_count=cit,
        deadline_terms=_count(c["deadline"], text),
        request_terms=_count(c["request"], text),
        question_terms=_count(c["question"], text),
        ttr=char_bigram_ttr(text),
        density=round(cit * 100 / n, 3) if n else 0.0,
        procedural_share=round(procedural_chars / total, 3) if total else 1.0,
    )


def rule_label(f: Features) -> str:
    c = _cfg()
    if f.chars < c["min_chars"] or f.procedural_share > c["proc_share"]:
        return PROCEDURAL
    actionable = f.request_terms + f.question_terms + f.deadline_terms > 0
    if (f.citation_count >= c["min_cit"] and actionable and f.density >= c["ask_density"]) \
            or f.density >= c["density"]:
        return SUBSTANTIVE
    return RHETORIC
