"""Entity masking (SPEC §5.2 track B).

Party names → [PARTY], politician names → [POLITICIAN], camp labels → [GROUP].
Masking is applied BEFORE any model sees the text; the model can therefore
only judge problem / evidence / law / remedy, not who is speaking.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Iterable

from .. import rules


class Masker:
    def __init__(self, politician_names: Iterable[str] = ()):
        cfg = rules.load("masking")
        names = {n.strip() for n in list(cfg.get("politician", [])) + list(politician_names) if n and n.strip()}
        titles = "|".join(map(re.escape, cfg.get("titles", [])))
        name_alts: list[str] = []
        for n in sorted(names, key=len, reverse=True):
            name_alts.append(re.escape(n))
            # Chinese 3-char names: also 「林委員德福」「卓院長榮泰」 and 「賴總統」
            if re.fullmatch(r"[一-鿿]{3}", n) and titles:
                sur, given = re.escape(n[0]), re.escape(n[1:])
                name_alts.append(f"{sur}(?:{titles}){given}")
        self._politician = re.compile("|".join(name_alts)) if name_alts else None
        self._surname_title = None
        if titles:
            surnames = {n[0] for n in cfg.get("politician", []) if re.fullmatch(r"[一-鿿]{3}", n)}
            if surnames:
                self._surname_title = re.compile(
                    f"(?:{'|'.join(map(re.escape, sorted(surnames)))})(?:總統|副總統|院長|主席|市長)")
        # longest first so 民主進步黨 wins over 民進黨 etc.
        self._party = re.compile("|".join(map(re.escape, sorted(cfg["party"], key=len, reverse=True))))
        self._group = re.compile("|".join(map(re.escape, sorted(cfg["group"], key=len, reverse=True))))

    def mask(self, text: str) -> str:
        t = self._party.sub("[PARTY]", text)
        t = self._group.sub("[GROUP]", t)
        if self._politician is not None:
            t = self._politician.sub("[POLITICIAN]", t)
        if self._surname_title is not None:
            t = self._surname_title.sub("[POLITICIAN]", t)
        return t


@lru_cache
def default_masker() -> Masker:
    return Masker()


def mask_entities(text: str, masker: Masker | None = None) -> str:
    return (masker or default_masker()).mask(text)
