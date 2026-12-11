"""Command line entry point:  tcm <command> [options]

  tcm migrate                         apply db/migrations/*.sql
  tcm ingest legislators --term 11    legislators + committees
  tcm ingest bills --term 11 --sessions 1-4
  tcm ingest votes --term 11 [--resolve-source]
  tcm ingest speeches --term 11 --sessions 1-4
  tcm nlp --term 11 [--reprocess]
  tcm metrics                         votes alignment + snapshot SQL
  tcm export --term 11                JSON for web/ + CSV snapshot
  tcm all --term 11 --sessions 1-4    everything above, in order
"""
from __future__ import annotations

import argparse
import logging
import sys

from .config import REPO_ROOT
from .db import DB_DIR, connect, migrate, pipeline_run, run_sql_file
from .raw_store import RawStore


def _sessions(spec: str) -> list[int]:
    out: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return out


def _api(conn):
    from .lyapi import LYAPI
    return LYAPI(RawStore(conn))


def cmd_migrate(conn, a):
    print("applied:", migrate(conn) or "nothing new")


def cmd_ingest(conn, a):
    from .ingest import bills, legislators, speeches, votes
    api = _api(conn)
    with pipeline_run(conn, f"ingest:{a.what}", term=a.term, sessions=a.sessions) as st:
        if a.what == "legislators":
            st["committees"] = legislators.upsert_committees(conn, api)
            st["legislators"] = legislators.upsert_legislators(conn, api, a.term)
        elif a.what == "bills":
            st.update(bills.ingest_bills(conn, api, a.term, _sessions(a.sessions), a.detail))
        elif a.what == "votes":
            st.update(votes.ingest_votes(conn, api, a.term, a.resolve_source))
        elif a.what == "speeches":
            st.update(speeches.ingest_speeches(conn, api, a.term, _sessions(a.sessions),
                                               tuple(a.meet_types.split(",")),
                                               refresh=getattr(a, "refresh", False)))
    print(a.what, dict(st))


def cmd_nlp(conn, a):
    from .transform import nlp_run
    with pipeline_run(conn, "nlp", term=a.term, reprocess=a.reprocess) as st:
        st.update(nlp_run.run(conn, a.term, reprocess=a.reprocess))
    print("nlp", dict(st))


def cmd_metrics(conn, a):
    with pipeline_run(conn, "metrics", min_chars=a.min_chars, min_votes=a.min_votes) as st:
        run_sql_file(conn, DB_DIR / "transforms" / "020_votes_alignment.sql")
        run_sql_file(conn, DB_DIR / "metrics" / "030_metrics_snapshot.sql",
                     min_chars=a.min_chars, min_votes=a.min_votes)
        st["rows"] = conn.execute("SELECT COUNT(*) FROM legislator_metrics_snapshot").fetchone()[0]
    print("metrics", dict(st))


def cmd_export(conn, a):
    from .export import export_all
    print("export", export_all(conn, a.term))


def cmd_report(conn, a):
    from .report import build
    print(build(conn, a.term, a.session))


def cmd_all(conn, a):
    cmd_migrate(conn, a)
    for what in ("legislators", "bills", "votes", "speeches"):
        a.what = what
        cmd_ingest(conn, a)
    cmd_nlp(conn, a)
    cmd_metrics(conn, a)
    cmd_export(conn, a)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="tcm", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp, sessions=True):
        sp.add_argument("--term", type=int, default=11)
        if sessions:
            sp.add_argument("--sessions", default="1-8", help="e.g. 1-4 or 3,4")

    sub.add_parser("migrate")
    ing = sub.add_parser("ingest")
    ing.add_argument("what", choices=["legislators", "bills", "votes", "speeches"])
    common(ing)
    ing.add_argument("--detail", action="store_true",
                     help="bills: also fetch /bill/{id} when a list item has no 對照表 (slow, rate limited)")
    ing.add_argument("--resolve-source", action="store_true",
                     help="votes: look up the official 公報 URL for each roll-call (1 extra request each)")
    ing.add_argument("--meet-types", default="院會,委員會")
    ing.add_argument("--refresh", action="store_true", help="speeches: re-fetch meetings already stored")
    nlp = sub.add_parser("nlp")
    common(nlp, sessions=False)
    nlp.add_argument("--reprocess", action="store_true")
    met = sub.add_parser("metrics")
    met.add_argument("--min-chars", type=int, default=2000)
    met.add_argument("--min-votes", type=int, default=10)
    exp = sub.add_parser("export")
    common(exp, sessions=False)
    rep = sub.add_parser("report")
    common(rep, sessions=False)
    rep.add_argument("--session", default=None, help="e.g. 11-5 (default: whole term)")
    al = sub.add_parser("all")
    common(al)
    al.add_argument("--detail", action="store_true")
    al.add_argument("--resolve-source", action="store_true")
    al.add_argument("--meet-types", default="院會,委員會")
    al.add_argument("--reprocess", action="store_true")
    al.add_argument("--min-chars", type=int, default=2000)
    al.add_argument("--min-votes", type=int, default=10)

    a = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if a.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    with connect() as conn:
        {"migrate": cmd_migrate, "ingest": cmd_ingest, "nlp": cmd_nlp, "metrics": cmd_metrics,
         "export": cmd_export, "report": cmd_report, "all": cmd_all}[a.cmd](conn, a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
