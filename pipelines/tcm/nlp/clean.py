"""Rule-based cleaning and segmentation (SPEC §5.1).

1. only legislator speech blocks are fed in (filtered at ingestion);
2. procedural phrases (rules/procedural.yaml) are removed;
3. the remaining text of one legislator's questioning turn is cut into
   150–400 character "topic paragraphs" on sentence boundaries.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from .. import rules

SENT_END = re.compile(r"(?<=[。！？!?；;])|\n+")
MIN_LEN, MAX_LEN = 150, 400


@lru_cache
def _procedural() -> tuple[list[re.Pattern], float, int]:
    cfg = rules.load("procedural")
    return ([re.compile(p) for p in cfg["patterns"]], float(cfg["procedural_share_threshold"]),
            int(cfg["min_content_chars"]))


def strip_procedural(text: str) -> tuple[str, int]:
    """Return (cleaned text, number of characters removed as procedural)."""
    pats, _, _ = _procedural()
    cleaned = text
    for p in pats:
        cleaned = p.sub("", cleaned)
    cleaned = re.sub(r"[ \t　]+", "", cleaned)
    cleaned = re.sub(r"^[，,。、\s]+", "", cleaned)
    original = len(re.sub(r"\s", "", text))
    return cleaned.strip(), max(0, original - len(re.sub(r"\s", "", cleaned)))


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in SENT_END.split(text)]
    out: list[str] = []
    for p in parts:
        if not p:
            continue
        # hard-wrap pathological run-on sentences
        while len(p) > MAX_LEN:
            cut = max(p.rfind("，", 0, MAX_LEN), p.rfind(",", 0, MAX_LEN))
            cut = cut + 1 if cut > MIN_LEN // 2 else MAX_LEN
            out.append(p[:cut])
            p = p[cut:]
        if p:
            out.append(p)
    return out


@dataclass
class Segment:
    text: str
    speech_ids: list[str] = field(default_factory=list)
    procedural_chars: int = 0

    @property
    def chars(self) -> int:
        return len(self.text)


def segment_turn(blocks: list[tuple[str, str]]) -> list[Segment]:
    """blocks: [(speech_id, text), ...] in order, all by one legislator in one
    questioning turn. Returns 150–400 char segments that remember which
    speech blocks they came from (for source links)."""
    sentences: list[tuple[str, str]] = []
    removed: dict[str, int] = {}
    for sid, text in blocks:
        cleaned, n_removed = strip_procedural(text)
        removed[sid] = n_removed
        sentences.extend((sid, s) for s in split_sentences(cleaned))

    segs: list[Segment] = []
    cur = Segment("")
    for sid, s in sentences:
        if cur.chars >= MIN_LEN and cur.chars + len(s) > MAX_LEN:
            segs.append(cur)
            cur = Segment("")
        cur.text += s
        if sid not in cur.speech_ids:
            cur.speech_ids.append(sid)
    if cur.text:
        if segs and cur.chars < MIN_LEN and segs[-1].chars + cur.chars <= MAX_LEN + MIN_LEN:
            segs[-1].text += cur.text
            segs[-1].speech_ids += [s for s in cur.speech_ids if s not in segs[-1].speech_ids]
        else:
            segs.append(cur)
    # attribute removed procedural chars to the first segment of each block
    seen: set[str] = set()
    for seg in segs:
        for sid in seg.speech_ids:
            if sid not in seen:
                seg.procedural_chars += removed.get(sid, 0)
                seen.add(sid)
    # blocks that were entirely procedural → a PROCEDURAL placeholder segment
    for sid, n in removed.items():
        if sid not in seen and n > 0:
            segs.append(Segment("", [sid], n))
    return segs
