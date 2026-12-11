"""Ingest 公報發言 (LYAPI /speeches): oral speech blocks spoken by legislators
(區塊種類=發言, 發言者身分=委員). Chair speech (主席) and officials' answers
are excluded at the source. Segmentation / NLP happens later in nlp_run.
"""
from __future__ import annotations

import logging

from ..lyapi import LYAPI, WindowExceeded
from .bills import normalise_name
from .common import as_list, parse_date
from .legislators import name_index

log = logging.getLogger(__name__)
SPEECH_FILTER = {"區塊種類": "發言", "發言者身分": "委員"}


def upsert_block(conn, b: dict, term: int, names: dict[str, str]) -> bool:
    sid = b.get("發言編號")
    text = b.get("內文") or ""
    if not sid or not text.strip():
        return False
    lid = names.get(normalise_name(b.get("發言者") or ""))
    session = b.get("會期")
    conn.execute(
        """INSERT INTO speech_blocks (speech_id, meet_id, meet_type, session_id, meeting_date,
               committee_codes, seq, turn_seq, speaker_name, legislator_id, text, chars, source_url)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (speech_id) DO UPDATE SET text = EXCLUDED.text, chars = EXCLUDED.chars,
               legislator_id = EXCLUDED.legislator_id, source_url = EXCLUDED.source_url""",
        (sid, b.get("會議代碼"), b.get("會議種類"),
         f"{term}-{int(session)}" if session is not None else None,
         parse_date(b.get("日期")), [int(c) for c in as_list(b.get("委員會代號"))],
         b.get("順序"), b.get("質詢輪次"), b.get("發言者"), lid, text,
         b.get("字數") or len(text),
         b.get("來源網址") or f"https://ly.govapi.tw/v2/speech/{sid}"),
    )
    return True


def ingest_speeches(conn, api: LYAPI, term: int, sessions: list[int],
                    meet_types: tuple[str, ...] = ("院會", "委員會")) -> dict:
    names = name_index(conn, term)
    stats = {"meets": 0, "blocks": 0}
    for s in sessions:
        for mtype in meet_types:
            for meet in api.meets(**{"屆": term, "會期": s, "會議種類": mtype,
                                      "資料狀態.有公報發言": "true"}):
                meet_id = meet.get("會議代碼")
                if not meet_id:
                    continue
                try:
                    blocks = list(api.speeches(**{"會議代碼": meet_id, **SPEECH_FILTER,
                                                  "sort": "順序<"}))
                except WindowExceeded:
                    log.warning("meet %s has >10000 speech blocks; skipped", meet_id)
                    continue
                for b in blocks:
                    if upsert_block(conn, b, term, names):
                        stats["blocks"] += 1
                stats["meets"] += 1
                conn.commit()
                if stats["meets"] % 20 == 0:
                    log.info("speeches %s-%s: %s meets, %s blocks", term, s, stats["meets"], stats["blocks"])
    return stats
