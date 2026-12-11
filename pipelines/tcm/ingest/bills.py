"""Ingest 委員提案的法律案 (LYAPI /bills) with sponsors and 對照表 diff ratio."""
from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path

import yaml

from ..lyapi import LYAPI
from ..transform.bill_diff import bill_diff
from .common import as_list, parse_date
from .legislators import camp_index, name_index

log = logging.getLogger(__name__)
RULES = Path(__file__).resolve().parents[1] / "rules" / "bill_status.yaml"


@lru_cache
def _status_rules() -> dict[str, list[re.Pattern]]:
    raw = yaml.safe_load(RULES.read_text(encoding="utf-8"))
    return {k: [re.compile(p) for p in v] for k, v in raw.items()}


def flow_statuses(bill: dict) -> list[str]:
    out = [str(step.get("狀態")) for step in as_list(bill.get("議案流程")) if isinstance(step, dict)
           and step.get("狀態")]
    if bill.get("議案狀態"):
        out.append(str(bill["議案狀態"]))
    return out


def classify_status(statuses: list[str]) -> tuple[bool, bool]:
    rules = _status_rules()
    hit = lambda key: any(p.search(s) for p in rules[key] for s in statuses)  # noqa: E731
    return hit("reached_review"), hit("passed_third")


def official_url(bill_no: str) -> str:
    return f"https://ppg.ly.gov.tw/ppg/bills/{bill_no}/details"


def normalise_name(n: str) -> str:
    return re.sub(r"\s+", "", str(n))


def upsert_bill(conn, api: LYAPI, bill: dict, term: int, session: int,
                names: dict[str, str], camps: dict[str, bool], fetch_detail: bool) -> bool:
    bill_no = bill.get("議案編號")
    if not bill_no:
        return False
    if fetch_detail and "對照表" not in bill:
        try:
            detail = api.bill(bill_no)
        except Exception as e:  # one bill's detail must not abort the whole run
            log.warning("bill detail %s skipped: %s", bill_no, e)
            detail = None
        if detail:
            bill = {**bill, **detail}

    proposers = [names[n] for n in map(normalise_name, as_list(bill.get("提案人"))) if n in names]
    cosigners = [names[n] for n in map(normalise_name, as_list(bill.get("連署人"))) if n in names]
    if not proposers:          # e.g. caucus (黨團) proposals — not attributable to one legislator
        return False

    statuses = flow_statuses(bill)
    reached, passed = classify_status(statuses)
    diff = bill_diff(bill.get("對照表"))
    proposer_camps = {camps.get(p) for p in proposers}
    cosigner_camps = {camps.get(c) for c in cosigners}
    # bipartisan: at least one cosigner from the other camp than the (first) proposer
    first_camp = camps.get(proposers[0])
    is_bipartisan = any(c is not None and c != first_camp for c in cosigner_camps | proposer_camps)

    conn.execute(
        """INSERT INTO bills (bill_id, proposer_id, title, proposal_date, status, diff_char_ratio,
               is_bipartisan, source_url, term, session_id, bill_category, proposal_source,
               reached_review, passed_third, flow_statuses, diff_rows, is_punctuation_only)
           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
           ON CONFLICT (bill_id) DO UPDATE SET
               proposer_id = EXCLUDED.proposer_id, title = EXCLUDED.title,
               proposal_date = EXCLUDED.proposal_date, status = EXCLUDED.status,
               diff_char_ratio = EXCLUDED.diff_char_ratio, is_bipartisan = EXCLUDED.is_bipartisan,
               source_url = EXCLUDED.source_url, session_id = EXCLUDED.session_id,
               bill_category = EXCLUDED.bill_category, proposal_source = EXCLUDED.proposal_source,
               reached_review = EXCLUDED.reached_review, passed_third = EXCLUDED.passed_third,
               flow_statuses = EXCLUDED.flow_statuses, diff_rows = EXCLUDED.diff_rows,
               is_punctuation_only = EXCLUDED.is_punctuation_only""",
        (bill_no, proposers[0], bill.get("議案名稱") or "(無名稱)",
         parse_date(bill.get("提案日期")) or parse_date(bill.get("最新進度日期")),
         bill.get("議案狀態"), diff.ratio, is_bipartisan, official_url(bill_no), term,
         f"{term}-{session}", bill.get("議案類別"), bill.get("提案來源"), reached, passed,
         statuses, diff.rows, diff.punctuation_only),
    )
    conn.execute("DELETE FROM bill_sponsors WHERE bill_id = %s", (bill_no,))
    for role, ids in (("proposer", proposers), ("cosigner", cosigners)):
        for i, lid in enumerate(dict.fromkeys(ids)):
            conn.execute(
                "INSERT INTO bill_sponsors (bill_id, legislator_id, role, ordinal) VALUES (%s,%s,%s,%s)"
                " ON CONFLICT DO NOTHING", (bill_no, lid, role, i))
    return True


def ingest_bills(conn, api: LYAPI, term: int, sessions: list[int], fetch_detail: bool = False) -> dict:
    names = name_index(conn, term)
    camps = camp_index(conn, term)
    stats = {"seen": 0, "stored": 0}
    for s in sessions:
        filters = {"屆": term, "會期": s, "提案來源": "委員提案", "議案類別": "法律案"}
        for bill in api.bills(**filters):
            stats["seen"] += 1
            if stats["seen"] == 1:   # cheap schema check, visible in the Actions log
                log.info("first bill keys: %s", sorted(bill.keys()))
            if upsert_bill(conn, api, bill, term, s, names, camps, fetch_detail):
                stats["stored"] += 1
            if stats["seen"] % 200 == 0:
                conn.commit()
                log.info("bills %s-%s: %s seen", term, s, stats["seen"])
        conn.commit()
    return stats
