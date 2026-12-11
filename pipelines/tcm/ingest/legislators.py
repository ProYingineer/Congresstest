"""Ingest 立法委員 (LYAPI /legislators) and 委員會 (LYAPI /committees)."""
from __future__ import annotations

import logging
import re

from ..config import settings
from ..lyapi import LYAPI
from .common import current_committee, parse_committee_entries, parse_date

log = logging.getLogger(__name__)


def legislator_id(term: int, item: dict) -> str:
    no = item.get("歷屆立法委員編號")
    return f"{term}-{no}" if no is not None else f"{term}-{item['委員姓名']}"


def upsert_committees(conn, api: LYAPI) -> int:
    n = 0
    for c in api.committees():
        code = c.get("委員會代號")
        if code is None:
            continue
        conn.execute(
            """INSERT INTO committees (committee_code, committee_name, committee_type, source_url)
               VALUES (%s, %s, %s, %s)
               ON CONFLICT (committee_code) DO UPDATE SET committee_name = EXCLUDED.committee_name,
                   committee_type = EXCLUDED.committee_type, source_url = EXCLUDED.source_url""",
            (int(code), c.get("委員會名稱"), str(c.get("委員會類別") or ""),
             api.api_url(f"committee/{code}")),
        )
        n += 1
    return n


def upsert_legislators(conn, api: LYAPI, term: int) -> int:
    n = 0
    for item in api.legislators(term):
        if int(item.get("屆", term)) != term:
            continue
        lid = legislator_id(term, item)
        name = item["委員姓名"]
        caucus = item.get("黨團") or item.get("黨籍")
        entries = parse_committee_entries(item.get("委員會"))
        conn.execute(
            """INSERT INTO legislators (legislator_id, term, name, party, is_ruling_party, constituency,
                   current_committee, caucus, is_active, left_date, photo_url, source_url)
               VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (legislator_id) DO UPDATE SET
                   name = EXCLUDED.name, party = EXCLUDED.party,
                   is_ruling_party = EXCLUDED.is_ruling_party, constituency = EXCLUDED.constituency,
                   current_committee = EXCLUDED.current_committee, caucus = EXCLUDED.caucus,
                   is_active = EXCLUDED.is_active, left_date = EXCLUDED.left_date,
                   photo_url = EXCLUDED.photo_url, source_url = EXCLUDED.source_url""",
            (lid, term, name, item.get("黨籍") or "無黨籍", settings.is_ruling(term, caucus),
             item.get("選區名稱"), current_committee(entries), caucus,
             (item.get("是否離職") or "否") == "否", parse_date(item.get("離職日期")),
             item.get("照片位址"), api.api_url(f"legislator/{term}/{name}")),
        )
        conn.execute("DELETE FROM legislator_committees WHERE legislator_id = %s", (lid,))
        for session_id, cname in set(entries):
            conn.execute(
                "INSERT INTO legislator_committees (legislator_id, session_id, committee_name)"
                " VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (lid, session_id, cname))
        n += 1
    conn.commit()
    return n


def name_index(conn, term: int) -> dict[str, str]:
    """委員姓名 → legislator_id for a term (names are unique within a term)."""
    return {re.sub(r"\s+", "", name): lid for lid, name in conn.execute(
        "SELECT legislator_id, name FROM legislators WHERE term = %s", (term,))}


def camp_index(conn, term: int) -> dict[str, bool]:
    return {lid: ruling for lid, ruling in conn.execute(
        "SELECT legislator_id, is_ruling_party FROM legislators WHERE term = %s", (term,))}
