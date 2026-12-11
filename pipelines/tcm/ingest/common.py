"""Small parsing helpers shared by ingestion modules."""
from __future__ import annotations

import datetime as dt
import re

# 「第11屆第2會期：經濟委員會」
COMMITTEE_RE = re.compile(r"第\s*(\d+)\s*屆第\s*(\d+)\s*會期[:：]\s*(.+)")
# 「中華民國114年12月19日 上午10時42分02秒」
ROC_DATE_RE = re.compile(r"(?:中華民國)?\s*(\d{2,3})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日")

# special (non-standing) committees, excluded when choosing current_committee
SPECIAL_COMMITTEES = {"程序委員會", "紀律委員會", "修憲委員會", "經費稽核委員會"}


def parse_date(v) -> dt.date | None:
    """Accepts '2020/02/01', '2021-10-06', '2021-10-06T..', ROC strings, or lists of those."""
    if v is None:
        return None
    if isinstance(v, list):
        for x in v:
            d = parse_date(x)
            if d:
                return d
        return None
    s = str(v).strip()
    if not s:
        return None
    m = ROC_DATE_RE.search(s)
    if m:
        y, mo, d = (int(x) for x in m.groups())
        return dt.date(y + 1911, mo, d)
    m = re.match(r"(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", s)
    if m:
        return dt.date(*(int(x) for x in m.groups()))
    return None


def parse_committee_entries(entries: list[str] | None) -> list[tuple[str, str]]:
    """['第11屆第2會期：經濟委員會', ...] -> [('11-2', '經濟委員會'), ...]"""
    out = []
    for e in entries or []:
        m = COMMITTEE_RE.match(str(e).strip())
        if m:
            term, sess, name = m.groups()
            out.append((f"{int(term)}-{int(sess)}", name.strip()))
    return out


def session_sort_key(session_id: str) -> tuple[int, int]:
    t, s = session_id.split("-")
    return int(t), int(s)


def current_committee(entries: list[tuple[str, str]]) -> str | None:
    standing = [(s, n) for s, n in entries if n not in SPECIAL_COMMITTEES]
    if not standing:
        return None
    latest = max(session_sort_key(s) for s, _ in standing)
    names = [n for s, n in standing if session_sort_key(s) == latest]
    return names[0]


def as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def session_from_meet_id(meet_id: str | None) -> str | None:
    """'院會-11-4-14' / '委員會-11-5-20-18' -> '11-4' / '11-5'"""
    if not meet_id:
        return None
    m = re.search(r"-(\d+)-(\d+)", meet_id)
    return f"{int(m.group(1))}-{int(m.group(2))}" if m else None
