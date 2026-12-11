"""Ingest 記名表決 (LYAPI /votes). One `votes` row per roll-call and one
`vote_records` row per legislator in office that day:
贊成 / 反對 / 棄權 / 未投票 (未投票 = absent, present-but-not-voting, or chairing).
"""
from __future__ import annotations

import datetime as dt
import logging
import re

from ..lyapi import LYAPI, WindowExceeded
from .common import as_list, parse_date, session_from_meet_id
from .legislators import name_index
from .bills import normalise_name

log = logging.getLogger(__name__)
CHOICES = ("贊成", "反對", "棄權", "未投票")


def _int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


_MD_RE = re.compile(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日")


def vote_date_of(v: dict) -> dt.date | None:
    """表決時間 is sometimes missing its year in the gazette text, e.g.
    「中華民國年3月20日 上午11時52分30秒」. The ROC year is then taken from the
    公報文件代碼 (first 3 digits, e.g. 1151901_00002 → 民國115年)."""
    d = parse_date(v.get("表決時間"))
    if d:
        return d
    m = _MD_RE.search(str(v.get("表決時間") or ""))
    doc = str(v.get("公報文件代碼") or v.get("表決代碼") or "")
    if m and re.match(r"\d{3}", doc):
        try:
            return dt.date(int(doc[:3]) + 1911, int(m.group(1)), int(m.group(2)))
        except ValueError:
            return None
    return None


def upsert_vote(conn, api: LYAPI, v: dict, names: dict[str, str], resolve_source: bool) -> int:
    vote_id = v.get("表決代碼")
    if not vote_id:
        return 0
    result = v.get("表決結果") or {}
    if isinstance(result, list):
        result = result[0] if result else {}
    counts = {k: _int(result.get(k) if isinstance(result, dict) else None)
              for k in ("出席人數", "贊成人數", "反對人數", "棄權人數")}
    # fall back to list lengths when 表決結果 is missing
    if counts["贊成人數"] is None:
        counts["贊成人數"] = len(as_list(v.get("贊成")))
        counts["反對人數"] = len(as_list(v.get("反對")))
        counts["棄權人數"] = len(as_list(v.get("棄權")))

    source_url = api.api_url(f"vote/{vote_id}")
    if resolve_source and v.get("發言編號"):
        sp = api.speech(v["發言編號"])
        if sp and sp.get("來源網址"):
            source_url = sp["來源網址"]           # the official 公報 document

    vote_date = vote_date_of(v)
    meet_id = v.get("會議代碼")
    conn.execute(
        """INSERT INTO votes (vote_id, term, session_id, meet_id, vote_date, subject, yes_count,
               no_count, abstain_count, present_count, announced_result, source_url)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (vote_id) DO UPDATE SET subject = EXCLUDED.subject,
               yes_count = EXCLUDED.yes_count, no_count = EXCLUDED.no_count,
               abstain_count = EXCLUDED.abstain_count, present_count = EXCLUDED.present_count,
               announced_result = EXCLUDED.announced_result, source_url = EXCLUDED.source_url""",
        (vote_id, _int(v.get("屆")), session_from_meet_id(meet_id), meet_id, vote_date,
         v.get("表決議題"), counts["贊成人數"], counts["反對人數"], counts["棄權人數"],
         counts["出席人數"], v.get("宣布結果"), source_url),
    )
    n = 0
    for choice in CHOICES:
        for raw_name in as_list(v.get(choice)):
            lid = names.get(normalise_name(raw_name))
            if not lid or not vote_date:
                continue
            conn.execute(
                """INSERT INTO vote_records (vote_id, legislator_id, vote_date, choice, source_url)
                   VALUES (%s,%s,%s,%s,%s)
                   ON CONFLICT (vote_id, legislator_id) DO UPDATE SET choice = EXCLUDED.choice,
                       source_url = EXCLUDED.source_url""",
                (vote_id, lid, vote_date, choice, source_url))
            n += 1
    return n


def _iter_votes(conn, api: LYAPI, term: int):
    """All roll-calls of a term. Falls back to per-meeting queries if the
    term has more than 10,000 roll-calls (ES window)."""
    try:
        yield from api.votes(**{"屆": term, "sort": "表決時間<"})
        return
    except WindowExceeded:
        log.info("votes for term %s exceed ES window; splitting by 院會 meeting", term)
    for meet in api.meets(**{"屆": term, "會議種類": "院會"}):
        yield from api.votes(**{"會議代碼": meet["會議代碼"]})


def ingest_votes(conn, api: LYAPI, term: int, resolve_source: bool = False) -> dict:
    names = name_index(conn, term)
    stats = {"votes": 0, "records": 0}
    for v in _iter_votes(conn, api, term):
        stats["records"] += upsert_vote(conn, api, v, names, resolve_source)
        stats["votes"] += 1
        if stats["votes"] % 200 == 0:
            conn.commit()
            log.info("votes: %s", stats["votes"])
    conn.commit()
    return stats
