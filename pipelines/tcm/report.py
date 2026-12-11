"""Plain-text run report (written to the CI log and the job summary), so a
run can be audited without downloading artifacts."""
from __future__ import annotations

from .export import METRICS


def build(conn, term: int, session: str | None = None) -> str:
    q = lambda sql, *p: conn.execute(sql, p).fetchall()  # noqa: E731
    out = [f"# Run report: term {term}", ""]
    (n_leg, n_bill, n_vote, n_rec, n_blk, n_meet, n_seg) = q(
        """SELECT (SELECT COUNT(*) FROM legislators WHERE term=%s),
                  (SELECT COUNT(*) FROM bills WHERE term=%s),
                  (SELECT COUNT(*) FROM votes WHERE term=%s),
                  (SELECT COUNT(*) FROM vote_records),
                  (SELECT COUNT(*) FROM speech_blocks),
                  (SELECT COUNT(DISTINCT meet_id) FROM speech_blocks),
                  (SELECT COUNT(*) FROM speech_segments)""", term, term, term)[0]
    out += [f"- legislators {n_leg}, bills {n_bill}, roll-calls {n_vote} ({n_rec} individual votes)",
            f"- speech blocks {n_blk} from {n_meet} meetings → {n_seg} segments", ""]
    out += ["## Speech coverage by session", "| session | meetings | blocks |", "|---|---|---|"]
    out += [f"| {s} | {m} | {b} |" for s, m, b in q(
        "SELECT session_id, COUNT(DISTINCT meet_id), COUNT(*) FROM speech_blocks GROUP BY 1 ORDER BY 1")]
    out += ["", "## Segment labels", "| label | segments | chars |", "|---|---|---|"]
    out += [f"| {t} | {n} | {c} |" for t, n, c in q(
        "SELECT speech_type, COUNT(*), SUM(char_count) FROM speech_segments GROUP BY 1 ORDER BY 1")]

    session = session or f"{term}-ALL"
    out += ["", f"## Metric distribution ({session}); n = legislators with a value",
            "| metric | camp | n | min | median | max |", "|---|---|---|---|---|---|"]
    for key, _dim, label, _unit in METRICS:
        for camp, n, lo, med, hi in q(f"""
                SELECT CASE WHEN l.is_ruling_party THEN 'ruling' ELSE 'opposition' END,
                       COUNT(m.{key}), MIN(m.{key}),
                       PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY m.{key}), MAX(m.{key})
                FROM legislator_metrics_snapshot m JOIN legislators l USING (legislator_id)
                WHERE m.session_id = %s GROUP BY 1 ORDER BY 1""", session):
            f = lambda v: "—" if v is None else f"{v:.3f}"  # noqa: E731
            out.append(f"| {label} | {camp} | {n} | {f(lo)} | {f(med)} | {f(hi)} |")

    out += ["", "## Bills", "| reached review | third reading | punctuation-only | bipartisan | avg diff ratio |",
            "|---|---|---|---|---|"]
    r = q("""SELECT AVG(reached_review::int), AVG(passed_third::int), SUM(is_punctuation_only::int),
                    AVG(is_bipartisan::int), AVG(diff_char_ratio) FROM bills WHERE term=%s""", term)[0]
    out.append("| " + " | ".join("—" if v is None else f"{float(v):.3f}" for v in r) + " |")
    r = q("""SELECT COUNT(DISTINCT b.bill_id) FILTER (WHERE s.role = 'cosigner'),
                    COUNT(*) FILTER (WHERE s.role = 'cosigner'), COUNT(DISTINCT b.bill_id)
             FROM bills b LEFT JOIN bill_sponsors s USING (bill_id) WHERE b.term=%s""", term)[0]
    out.append(f"- bills with ≥1 matched cosigner: {r[0]} of {r[2]} ({r[1]} cosigner rows)")
    r = q("""SELECT COUNT(*), COUNT(*) FILTER (WHERE x.flag), MIN(x.bill_id) FROM (
               SELECT b.bill_id, b.is_bipartisan AS flag FROM bills b
               JOIN bill_sponsors s USING (bill_id) JOIN legislators l USING (legislator_id)
               WHERE b.term=%s GROUP BY b.bill_id, b.is_bipartisan
               HAVING COUNT(DISTINCT l.is_ruling_party) > 1) x""", term)[0]
    out.append(f"- bills whose sponsors span both camps: {r[0]} (flagged bipartisan: {r[1]}; e.g. {r[2]})")
    for row in q("""SELECT b.bill_id, s.role, l.name, l.caucus, l.is_ruling_party FROM bills b
                    JOIN bill_sponsors s USING (bill_id) JOIN legislators l USING (legislator_id)
                    WHERE b.bill_id = '202110082190000' ORDER BY s.role, s.ordinal""", ):
        out.append(f"  - probe {row}")
    out.append(f"  - camps {q('SELECT caucus, is_ruling_party, COUNT(*) FROM legislators GROUP BY 1,2')}")
    return "\n".join(out)
