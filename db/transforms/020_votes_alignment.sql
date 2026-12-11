-- =====================================================================
-- 020_votes_alignment.sql
-- Derives vote_margin_ratio and is_party_majority_aligned.
-- Pure SQL so anyone can audit / re-run it against the snapshot.
--
-- vote_margin_ratio  = |贊成 − 反對| / (贊成 + 反對)      (NULL if both 0)
-- party majority     = the most common choice among the caucus members
--                      who actually voted (贊成/反對/棄權) on that roll-call.
--                      A tie → no majority → aligned = NULL (not counted).
-- aligned            = choice = party majority choice.
--                      未投票 (absent / present-not-voting / chair) → NULL.
-- Legislators whose caucus has < 3 voting members on a roll-call → NULL.
-- =====================================================================

UPDATE votes
SET vote_margin_ratio = CASE
        WHEN COALESCE(yes_count, 0) + COALESCE(no_count, 0) = 0 THEN NULL
        ELSE ABS(yes_count - no_count)::float / (yes_count + no_count)
    END;

UPDATE vote_records vr
SET vote_margin_ratio = v.vote_margin_ratio
FROM votes v
WHERE v.vote_id = vr.vote_id;

UPDATE vote_records SET is_party_majority_aligned = NULL;

WITH caucus_counts AS (
    SELECT vr.vote_id, l.caucus, vr.choice, COUNT(*) AS n
    FROM vote_records vr
    JOIN legislators l USING (legislator_id)
    WHERE vr.choice IN ('贊成', '反對', '棄權')
      AND l.caucus IS NOT NULL
    GROUP BY vr.vote_id, l.caucus, vr.choice
),
ranked AS (
    SELECT *,
           RANK() OVER (PARTITION BY vote_id, caucus ORDER BY n DESC) AS rk,
           SUM(n) OVER (PARTITION BY vote_id, caucus) AS caucus_voters
    FROM caucus_counts
),
majority AS (
    -- keep only unambiguous majorities (exactly one choice at rank 1)
    SELECT vote_id, caucus, MIN(choice) AS majority_choice
    FROM ranked
    WHERE rk = 1 AND caucus_voters >= 3
    GROUP BY vote_id, caucus
    HAVING COUNT(*) = 1
)
UPDATE vote_records vr
SET is_party_majority_aligned = (vr.choice = m.majority_choice)
FROM legislators l, majority m
WHERE l.legislator_id = vr.legislator_id
  AND m.vote_id = vr.vote_id
  AND m.caucus = l.caucus
  AND vr.choice IN ('贊成', '反對', '棄權');
