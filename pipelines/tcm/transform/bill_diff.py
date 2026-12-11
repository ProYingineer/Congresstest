"""條文實質變動量 (Diff Char Ratio).

LYAPI parses each bill's 對照表 into tables of rows. A row is one article,
with columns named after the table header (see LYAPI BillParser.php):
    修正 / 現行 / 說明         amendment of an existing article
    修正 / 現行法 / 說明       same, alternative header
    增訂 / 說明               new article (no existing text)
    再修正 / 修正 / 現行 / 說明  re-amendment
    名稱 / 說明               law title row

For each row we normalise both texts (drop whitespace, punctuation and the
article number prefix) and count the characters that differ using difflib.
A row whose texts become identical after normalisation is a
punctuation/whitespace-only change and contributes 0.

    diff_char_ratio(bill) = Σ changed_chars / Σ max(len(new), len(old))

New articles (增訂, or 修正 with empty 現行) count as fully changed (1.0).
A bill whose ratio is 0 but which has rows is flagged is_punctuation_only.
"""
from __future__ import annotations

import difflib
import re
import unicodedata
from dataclasses import dataclass

_ARTICLE_PREFIX = re.compile(r"^第[一二三四五六七八九十百千零〇\d]+條(之[一二三四五六七八九十\d]+)?")

NEW_COLS = ("再修正", "修正", "增訂", "名稱")
OLD_COLS = ("現行", "現行法")


def normalise(text: str | None) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = re.sub(r"\s+", "", t)
    t = _ARTICLE_PREFIX.sub("", t)
    # drop every Unicode punctuation (P*), separator (Z*) and symbol-dash char
    t = "".join(ch for ch in t if not unicodedata.category(ch)[0] in ("P", "Z"))
    return t


def changed_chars(new: str, old: str) -> int:
    if not old:
        return len(new)
    if not new:
        return len(old)
    sm = difflib.SequenceMatcher(a=old, b=new, autojunk=False)
    changed = 0
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag != "equal":
            changed += max(i2 - i1, j2 - j1)
    return changed


@dataclass
class DiffResult:
    ratio: float | None
    rows: int
    punctuation_only: bool


def row_texts(row: dict) -> tuple[str, str]:
    new = next((row[c] for c in NEW_COLS if row.get(c)), "")
    old = next((row[c] for c in OLD_COLS if row.get(c)), "")
    return new, old


def bill_diff(tables: list | None) -> DiffResult:
    changed = 0
    base = 0
    n_rows = 0
    for table in tables or []:
        rows = table.get("rows") if isinstance(table, dict) else None
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            new_raw, old_raw = row_texts(row)
            if not new_raw and not old_raw:
                continue
            new, old = normalise(new_raw), normalise(old_raw)
            n_rows += 1
            base += max(len(new), len(old))
            changed += changed_chars(new, old)
    if n_rows == 0 or base == 0:
        return DiffResult(None, n_rows, False)
    ratio = changed / base
    return DiffResult(round(ratio, 4), n_rows, ratio == 0)
