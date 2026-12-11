-- =====================================================================
-- 030_metrics_snapshot.sql
-- Builds legislator_metrics_snapshot for every session ('11-3') and the
-- whole term ('11-ALL'). No composite score, no labels: only raw ratios
-- and two percentile ranks (PERCENT_RANK, 0 = lowest, 1 = highest):
--   pr_all_legislators : vs. every legislator in the same session_id
--   pr_same_camp       : vs. legislators of the same camp (ruling / opposition)
-- A metric is NULL when the sample is too small (thresholds below), and a
-- NULL metric gets no PR. Direction (is higher better?) is NOT decided
-- here; the voter decides it in the browser.
--
-- Parameters (psql -v): min_chars (default 2000), min_votes (default 10)
-- =====================================================================
\if :{?min_chars} \else \set min_chars 2000 \endif
\if :{?min_votes} \else \set min_votes 10 \endif

BEGIN;
DELETE FROM legislator_metrics_snapshot;

-- ---------- topic categories (N fixed by the open rules file) ---------
CREATE TEMP TABLE topic_categories (tag VARCHAR(30) PRIMARY KEY) ON COMMIT DROP;
INSERT INTO topic_categories (tag) VALUES
  ('財政預算'), ('物價與產業經濟'), ('醫療長照與社福'), ('居住與交通建設'),
  ('教育與科技'), ('能源與環境'), ('司法與法制'), ('國防與外交');

-- ---------- per-segment facts, expanded to session + term buckets -----
CREATE TEMP TABLE seg AS
SELECT s.legislator_id,
       b.bucket AS session_id,
       s.speech_type,
       s.char_count,
       s.topic_tags,
       s.is_long_term_topic,
       -- does this segment come from a meeting of one of the legislator's
       -- own committees for that session?
       EXISTS (
           SELECT 1
           FROM legislator_committees lc
           JOIN committees c ON c.committee_name = lc.committee_name
           WHERE lc.legislator_id = s.legislator_id
             AND lc.session_id = s.session_id
             AND c.committee_code = ANY (s.committee_codes)
       ) AS in_own_committee
FROM speech_segments s
JOIN legislators l USING (legislator_id)
CROSS JOIN LATERAL (VALUES (s.session_id), (l.term || '-ALL')) AS b(bucket)
WHERE s.legislator_id IS NOT NULL AND s.session_id IS NOT NULL;

CREATE TEMP TABLE speech_m AS
SELECT legislator_id, session_id,
       SUM(char_count) FILTER (WHERE speech_type <> 'PROCEDURAL')                       AS n_chars,
       SUM(char_count) FILTER (WHERE speech_type = 'SUBSTANTIVE')                       AS n_sub,
       SUM(char_count) FILTER (WHERE speech_type <> 'PROCEDURAL' AND in_own_committee)  AS n_own,
       SUM(char_count) FILTER (WHERE speech_type = 'SUBSTANTIVE' AND is_long_term_topic) AS n_long
FROM seg
GROUP BY legislator_id, session_id;

-- topic distribution: a segment with k tags contributes char_count/k to each
CREATE TEMP TABLE topic_m AS
WITH t AS (
    SELECT seg.legislator_id, seg.session_id, tag,
           seg.char_count::float / cardinality(seg.topic_tags) AS w
    FROM seg
    CROSS JOIN LATERAL unnest(seg.topic_tags) AS tag
    WHERE seg.speech_type = 'SUBSTANTIVE' AND cardinality(seg.topic_tags) > 0
),
agg AS (
    SELECT legislator_id, session_id, t.tag, SUM(w) AS w
    FROM t JOIN topic_categories c ON c.tag = t.tag
    GROUP BY legislator_id, session_id, t.tag
),
p AS (
    SELECT legislator_id, session_id, tag, w / SUM(w) OVER (PARTITION BY legislator_id, session_id) AS p
    FROM agg
)
SELECT legislator_id, session_id,
       -- normalized Shannon entropy  H' = −Σ p ln p / ln N
       GREATEST(0.0, -SUM(p * LN(p)) / LN((SELECT COUNT(*) FROM topic_categories))) AS entropy,
       jsonb_object_agg(tag, ROUND(p::numeric, 4))                    AS distribution
FROM p
WHERE p > 0
GROUP BY legislator_id, session_id;

-- ---------- bills (legislator as 提案人) ------------------------------
CREATE TEMP TABLE bill_m AS
SELECT bs.legislator_id, b2.bucket AS session_id,
       COUNT(*)                                                         AS n_bills,
       AVG(CASE WHEN b.reached_review OR b.passed_third THEN 1 ELSE 0 END)::float AS pass_rate,
       AVG(CASE WHEN b.passed_third THEN 1 ELSE 0 END)::float           AS third_rate,
       AVG(b.diff_char_ratio)                                           AS avg_diff,
       AVG(CASE WHEN b.is_bipartisan THEN 1 ELSE 0 END)::float          AS bipartisan_rate
FROM bill_sponsors bs
JOIN bills b USING (bill_id)
JOIN legislators l ON l.legislator_id = bs.legislator_id
CROSS JOIN LATERAL (VALUES (b.session_id), (l.term || '-ALL')) AS b2(bucket)
WHERE bs.role = 'proposer' AND b.session_id IS NOT NULL
GROUP BY bs.legislator_id, b2.bucket;

-- ---------- votes ----------------------------------------------------
CREATE TEMP TABLE vote_m AS
SELECT vr.legislator_id, b.bucket AS session_id,
       COUNT(*) FILTER (WHERE vr.is_party_majority_aligned IS NOT NULL)                AS n_aligned_base,
       AVG(CASE WHEN vr.is_party_majority_aligned THEN 1.0 ELSE 0.0 END)
           FILTER (WHERE vr.is_party_majority_aligned IS NOT NULL)                     AS loyalty,
       COUNT(*) FILTER (WHERE vr.choice IN ('贊成','反對','棄權'))                      AS n_cast,
       COUNT(*) FILTER (WHERE v.vote_margin_ratio < 0.15)                               AS n_contro,
       AVG(CASE WHEN vr.choice IN ('未投票','棄權') THEN 1.0 ELSE 0.0 END)
           FILTER (WHERE v.vote_margin_ratio < 0.15)                                    AS contro_absence
FROM vote_records vr
JOIN votes v USING (vote_id)
JOIN legislators l ON l.legislator_id = vr.legislator_id
CROSS JOIN LATERAL (VALUES (v.session_id), (l.term || '-ALL')) AS b(bucket)
WHERE v.session_id IS NOT NULL
GROUP BY vr.legislator_id, b.bucket;

-- ---------- raw metrics (with minimum-sample guards) ------------------
CREATE TEMP TABLE raw_m AS
WITH keys AS (
    SELECT legislator_id, session_id FROM speech_m
    UNION SELECT legislator_id, session_id FROM bill_m
    UNION SELECT legislator_id, session_id FROM vote_m
)
SELECT k.legislator_id, k.session_id, l.is_ruling_party,
       CASE WHEN s.n_chars >= :min_chars THEN s.n_sub::float / s.n_chars END                    AS substance_ratio,
       CASE WHEN s.n_sub   >= :min_chars THEN t.entropy END                                      AS topic_diversity_entropy,
       CASE WHEN s.n_chars >= :min_chars THEN COALESCE(s.n_own, 0)::float / s.n_chars END        AS committee_focus_ratio,
       CASE WHEN s.n_sub   >= :min_chars THEN COALESCE(s.n_long, 0)::float / s.n_sub END         AS long_term_focus_ratio,
       bm.pass_rate        AS bill_pass_rate,
       bm.third_rate       AS bill_third_reading_rate,
       bm.avg_diff         AS avg_diff_char_ratio,
       bm.bipartisan_rate  AS bipartisan_rate,
       CASE WHEN vm.n_aligned_base >= :min_votes THEN vm.loyalty END                             AS party_loyalty_rate,
       CASE WHEN vm.n_contro >= 3 THEN vm.contro_absence END                                     AS controversial_absence_rate,
       COALESCE(s.n_chars, 0) AS n_speech_chars,
       COALESCE(s.n_sub, 0)   AS n_substantive_chars,
       COALESCE(bm.n_bills, 0) AS n_bills,
       COALESCE(vm.n_cast, 0)  AS n_votes_cast,
       COALESCE(vm.n_contro, 0) AS n_controversial_votes,
       t.distribution AS topic_distribution
FROM keys k
JOIN legislators l USING (legislator_id)
LEFT JOIN speech_m s USING (legislator_id, session_id)
LEFT JOIN topic_m  t USING (legislator_id, session_id)
LEFT JOIN bill_m  bm USING (legislator_id, session_id)
LEFT JOIN vote_m  vm USING (legislator_id, session_id);

-- ---------- dual-baseline percentile ranks ---------------------------
-- PARTITION BY (metric IS NULL) keeps NULLs out of the ranking population.
INSERT INTO legislator_metrics_snapshot (
    legislator_id, session_id,
    substance_ratio, topic_diversity_entropy, committee_focus_ratio,
    bill_pass_rate, party_loyalty_rate, controversial_absence_rate,
    bill_third_reading_rate, avg_diff_char_ratio, bipartisan_rate, long_term_focus_ratio,
    n_speech_chars, n_substantive_chars, n_bills, n_votes_cast, n_controversial_votes,
    topic_distribution, pr_all_legislators, pr_same_camp, updated_at)
SELECT r.legislator_id, r.session_id,
       r.substance_ratio, r.topic_diversity_entropy, r.committee_focus_ratio,
       r.bill_pass_rate, r.party_loyalty_rate, r.controversial_absence_rate,
       r.bill_third_reading_rate, r.avg_diff_char_ratio, r.bipartisan_rate, r.long_term_focus_ratio,
       r.n_speech_chars, r.n_substantive_chars, r.n_bills, r.n_votes_cast, r.n_controversial_votes,
       r.topic_distribution,
       jsonb_strip_nulls(jsonb_build_object(
         'substance_ratio',            CASE WHEN r.substance_ratio            IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.substance_ratio            IS NULL ORDER BY r.substance_ratio)::numeric, 4) END,
         'topic_diversity_entropy',    CASE WHEN r.topic_diversity_entropy    IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.topic_diversity_entropy    IS NULL ORDER BY r.topic_diversity_entropy)::numeric, 4) END,
         'committee_focus_ratio',      CASE WHEN r.committee_focus_ratio      IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.committee_focus_ratio      IS NULL ORDER BY r.committee_focus_ratio)::numeric, 4) END,
         'long_term_focus_ratio',      CASE WHEN r.long_term_focus_ratio      IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.long_term_focus_ratio      IS NULL ORDER BY r.long_term_focus_ratio)::numeric, 4) END,
         'bill_pass_rate',             CASE WHEN r.bill_pass_rate             IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.bill_pass_rate             IS NULL ORDER BY r.bill_pass_rate)::numeric, 4) END,
         'avg_diff_char_ratio',        CASE WHEN r.avg_diff_char_ratio        IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.avg_diff_char_ratio        IS NULL ORDER BY r.avg_diff_char_ratio)::numeric, 4) END,
         'bipartisan_rate',            CASE WHEN r.bipartisan_rate            IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.bipartisan_rate            IS NULL ORDER BY r.bipartisan_rate)::numeric, 4) END,
         'party_loyalty_rate',         CASE WHEN r.party_loyalty_rate         IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.party_loyalty_rate         IS NULL ORDER BY r.party_loyalty_rate)::numeric, 4) END,
         'controversial_absence_rate', CASE WHEN r.controversial_absence_rate IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.controversial_absence_rate IS NULL ORDER BY r.controversial_absence_rate)::numeric, 4) END
       )),
       jsonb_strip_nulls(jsonb_build_object(
         'substance_ratio',            CASE WHEN r.substance_ratio            IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.substance_ratio            IS NULL ORDER BY r.substance_ratio)::numeric, 4) END,
         'topic_diversity_entropy',    CASE WHEN r.topic_diversity_entropy    IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.topic_diversity_entropy    IS NULL ORDER BY r.topic_diversity_entropy)::numeric, 4) END,
         'committee_focus_ratio',      CASE WHEN r.committee_focus_ratio      IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.committee_focus_ratio      IS NULL ORDER BY r.committee_focus_ratio)::numeric, 4) END,
         'long_term_focus_ratio',      CASE WHEN r.long_term_focus_ratio      IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.long_term_focus_ratio      IS NULL ORDER BY r.long_term_focus_ratio)::numeric, 4) END,
         'bill_pass_rate',             CASE WHEN r.bill_pass_rate             IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.bill_pass_rate             IS NULL ORDER BY r.bill_pass_rate)::numeric, 4) END,
         'avg_diff_char_ratio',        CASE WHEN r.avg_diff_char_ratio        IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.avg_diff_char_ratio        IS NULL ORDER BY r.avg_diff_char_ratio)::numeric, 4) END,
         'bipartisan_rate',            CASE WHEN r.bipartisan_rate            IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.bipartisan_rate            IS NULL ORDER BY r.bipartisan_rate)::numeric, 4) END,
         'party_loyalty_rate',         CASE WHEN r.party_loyalty_rate         IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.party_loyalty_rate         IS NULL ORDER BY r.party_loyalty_rate)::numeric, 4) END,
         'controversial_absence_rate', CASE WHEN r.controversial_absence_rate IS NOT NULL THEN ROUND(PERCENT_RANK() OVER (PARTITION BY r.session_id, r.is_ruling_party, r.controversial_absence_rate IS NULL ORDER BY r.controversial_absence_rate)::numeric, 4) END
       )),
       NOW()
FROM raw_m r;

COMMIT;
