"""Export the metrics snapshot as static JSON (for the Next.js site) and CSV
(per-session open-audit snapshot, SPEC §1 "Open Audit")."""
from __future__ import annotations

import csv
import datetime as dt
import json
import logging
from pathlib import Path

from .config import REPO_ROOT, settings
from .db import git_sha

log = logging.getLogger(__name__)

METRICS = [
    # key, dimension, label, unit
    ("substance_ratio", "議題光譜與問政平衡", "實質問政比", "ratio"),
    ("topic_diversity_entropy", "議題光譜與問政平衡", "議題多樣性指數 H'", "index"),
    ("committee_focus_ratio", "議題光譜與問政平衡", "本業專注度", "ratio"),
    ("bill_pass_rate", "實質立法與修法品質", "法案存活率", "ratio"),
    ("avg_diff_char_ratio", "實質立法與修法品質", "條文實質變動量", "ratio"),
    ("bipartisan_rate", "實質立法與修法品質", "跨黨派連署率", "ratio"),
    ("party_loyalty_rate", "表決紀錄與獨立意志", "黨團一致率", "ratio"),
    ("controversial_absence_rate", "表決紀錄與獨立意志", "爭議案迴避率", "ratio"),
    ("long_term_focus_ratio", "國家長遠規劃投入度", "前瞻議題投入度", "ratio"),
]
EXTRA = ["bill_third_reading_rate", "n_speech_chars", "n_substantive_chars", "n_bills",
         "n_votes_cast", "n_controversial_votes", "topic_distribution"]


def _q(conn, sql, *params):
    cur = conn.execute(sql, params)
    cols = [c.name for c in cur.description]
    return [dict(zip(cols, r)) for r in cur.fetchall()]


def _json_default(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    return str(o)


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, default=_json_default, separators=(",", ":")),
                    encoding="utf-8")


def export_all(conn, term: int, out_dir: Path | None = None, csv_dir: Path | None = None) -> dict:
    out = Path(out_dir or settings.export_dir)
    csv_out = Path(csv_dir or REPO_ROOT / "exports")
    sessions = [r["session_id"] for r in _q(conn,
        "SELECT DISTINCT session_id FROM legislator_metrics_snapshot WHERE session_id LIKE %s",
        f"{term}-%")]
    sessions.sort(key=lambda s: (s.endswith("ALL"), int(s.split("-")[1]) if not s.endswith("ALL") else 0))

    meta = {
        "term": term,
        "sessions": sessions,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "git_sha": git_sha(),
        "metrics": [{"key": k, "dimension": d, "label": l, "unit": u} for k, d, l, u in METRICS],
        "source_counts": _q(conn, """SELECT
            (SELECT COUNT(*) FROM legislators WHERE term=%s) AS legislators,
            (SELECT COUNT(*) FROM bills WHERE term=%s) AS bills,
            (SELECT COUNT(*) FROM votes WHERE term=%s) AS votes,
            (SELECT COUNT(*) FROM speech_segments s JOIN legislators l USING (legislator_id) WHERE l.term=%s) AS segments,
            (SELECT COUNT(*) FROM raw_archive) AS raw_objects""", term, term, term, term)[0],
    }
    _write(out / "meta.json", meta)

    legislators = _q(conn, """SELECT legislator_id, name, party, caucus, is_ruling_party, constituency,
                                     current_committee, is_active, photo_url, source_url
                              FROM legislators WHERE term = %s ORDER BY name""", term)
    _write(out / "legislators.json", legislators)

    for s in sessions:
        rows = _q(conn, f"""SELECT m.legislator_id, {', '.join('m.' + k for k, *_ in METRICS)},
                                  {', '.join('m.' + k for k in EXTRA)},
                                  m.pr_all_legislators, m.pr_same_camp
                           FROM legislator_metrics_snapshot m WHERE m.session_id = %s""", s)
        _write(out / "snapshot" / f"{s}.json", rows)
        csv_out.mkdir(parents=True, exist_ok=True)
        with open(csv_out / f"snapshot-{s}.csv", "w", newline="", encoding="utf-8-sig") as fh:
            if rows:
                w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
                w.writeheader()
                for r in rows:
                    w.writerow({k: json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v
                                for k, v in r.items()})

    for leg in legislators:
        lid = leg["legislator_id"]
        detail = {
            "legislator": leg,
            "committees": _q(conn, "SELECT session_id, committee_name FROM legislator_committees"
                                   " WHERE legislator_id=%s ORDER BY session_id", lid),
            "metrics": _q(conn, "SELECT * FROM legislator_metrics_snapshot WHERE legislator_id=%s", lid),
            "bills": _q(conn, """SELECT b.bill_id, b.title, b.proposal_date, b.status, b.diff_char_ratio,
                                        b.is_bipartisan, b.reached_review, b.passed_third,
                                        b.is_punctuation_only, b.source_url
                                 FROM bill_sponsors bs JOIN bills b USING (bill_id)
                                 WHERE bs.legislator_id=%s AND bs.role='proposer'
                                 ORDER BY b.proposal_date DESC LIMIT 300""", lid),
            "controversial_votes": _q(conn, """SELECT v.vote_id, v.vote_date, v.subject, vr.choice,
                                        vr.is_party_majority_aligned, v.vote_margin_ratio,
                                        v.yes_count, v.no_count, v.abstain_count, v.source_url
                                 FROM vote_records vr JOIN votes v USING (vote_id)
                                 WHERE vr.legislator_id=%s AND v.vote_margin_ratio < 0.15
                                 ORDER BY v.vote_date DESC LIMIT 300""", lid),
            "dissent_votes": _q(conn, """SELECT v.vote_id, v.vote_date, v.subject, vr.choice, v.source_url
                                 FROM vote_records vr JOIN votes v USING (vote_id)
                                 WHERE vr.legislator_id=%s AND vr.is_party_majority_aligned = FALSE
                                 ORDER BY v.vote_date DESC LIMIT 100""", lid),
            "sample_segments": _q(conn, """SELECT segment_id, meeting_date, committee_name, raw_text,
                                        speech_type, citation_count, topic_tags, source_url
                                 FROM speech_segments WHERE legislator_id=%s AND speech_type='SUBSTANTIVE'
                                 ORDER BY citation_count DESC, meeting_date DESC LIMIT 10""", lid),
        }
        _write(out / "legislators" / f"{lid}.json", detail)
    log.info("exported %d legislators, %d sessions to %s", len(legislators), len(sessions), out)
    return {"legislators": len(legislators), "sessions": sessions}
