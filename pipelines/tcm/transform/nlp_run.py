"""speech_blocks → speech_segments: clean, segment, mask, classify, tag."""
from __future__ import annotations

import json
import logging
import uuid
from collections import defaultdict
from itertools import groupby

from ..config import settings
from ..nlp import classify, features, topics
from ..nlp.clean import segment_turn
from ..nlp.mask import Masker

log = logging.getLogger(__name__)
NS = uuid.UUID("5d8f8a51-6b0e-4c0a-9a43-2f4b1d0e7c11")


def _committee_names(conn) -> dict[int, str]:
    return dict(conn.execute("SELECT committee_code, committee_name FROM committees"))


def _politician_names(conn) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT name FROM legislators")]


def run(conn, term: int, meet_ids: list[str] | None = None, reprocess: bool = False,
        batch_meets: int = 50) -> dict:
    masker = Masker(_politician_names(conn))
    model = classify.from_settings()
    tagger = topics.LexiconTagger()
    embedder = None
    if settings.embed_model:
        embedder = topics.EmbeddingTagger(settings.embed_model)
        tagger = embedder
    cnames = _committee_names(conn)
    version = model.version if model else classify.CLASSIFIER_VERSION_RULES

    if meet_ids is None:
        q = """SELECT DISTINCT b.meet_id FROM speech_blocks b
               JOIN legislators l USING (legislator_id)
               WHERE l.term = %s"""
        if not reprocess:
            q += " AND NOT EXISTS (SELECT 1 FROM speech_segments s WHERE s.meet_id = b.meet_id)"
        meet_ids = [r[0] for r in conn.execute(q, (term,))]

    stats = defaultdict(int)
    for i, meet_id in enumerate(meet_ids, 1):
        rows = conn.execute(
            """SELECT speech_id, legislator_id, COALESCE(turn_seq, -1), seq, text, meeting_date,
                      session_id, committee_codes, meet_type, source_url
               FROM speech_blocks WHERE meet_id = %s AND legislator_id IS NOT NULL
               ORDER BY legislator_id, COALESCE(turn_seq, -1), seq""", (meet_id,)).fetchall()
        conn.execute("DELETE FROM speech_segments WHERE meet_id = %s", (meet_id,))
        for (lid, turn), grp in groupby(rows, key=lambda r: (r[1], r[2])):
            grp = list(grp)
            first = grp[0]
            meeting_date, session_id, codes, meet_type, source_url = first[5:10]
            committee_name = "院會" if meet_type == "院會" else (
                "、".join(cnames.get(c, str(c)) for c in (codes or [])) or str(meet_type or "未知"))
            src = {r[0]: r[9] for r in grp}
            segs = segment_turn([(r[0], r[4]) for r in grp])
            texts = [s.text for s in segs]
            embs = embedder.embed(texts) if embedder and texts else [None] * len(segs)
            for k, (seg, emb) in enumerate(zip(segs, embs)):
                f = features.extract(seg.text, seg.procedural_chars)
                rule = features.rule_label(f)
                masked = masker.mask(seg.text) if seg.text else ""
                model_label = model.classify(masked) if (model and rule != features.PROCEDURAL) else None
                final = classify.combine(rule, model_label)
                tags = tagger.tag(seg.text, emb) if final == features.SUBSTANTIVE else []
                seg_id = uuid.uuid5(NS, f"{meet_id}|{lid}|{turn}|{k}|{','.join(seg.speech_ids)}")
                conn.execute(
                    """INSERT INTO speech_segments (segment_id, legislator_id, meeting_date,
                           committee_name, raw_text, masked_text, char_count, speech_type,
                           citation_count, topic_tags, embedding, source_url, session_id, meet_id,
                           committee_codes, speech_ids, segment_seq, speech_type_rule,
                           speech_type_model, features, classifier_version, is_long_term_topic)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::vector,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    (seg_id, lid, meeting_date, committee_name[:50], seg.text, masked,
                     seg.chars + seg.procedural_chars if final == features.PROCEDURAL else seg.chars,
                     final, f.citation_count, tags,
                     (json.dumps([float(x) for x in emb]) if emb is not None else None),
                     src.get(seg.speech_ids[0]) if seg.speech_ids else source_url,
                     session_id, meet_id, codes, seg.speech_ids, k, rule, model_label,
                     json.dumps(f.as_dict(), ensure_ascii=False), version,
                     final == features.SUBSTANTIVE and topics.is_long_term(seg.text)),
                )
                stats[final] += 1
        if i % batch_meets == 0:
            conn.commit()
            log.info("nlp: %d/%d meetings", i, len(meet_ids))
        stats["meets"] += 1
    conn.commit()
    return dict(stats)
