-- =====================================================================
-- 001_core_schema.sql
-- Core tables from SPEC §6, plus a few lineage/extension columns.
-- Every fact table keeps source_url (Data Lineage principle).
-- Columns marked "EXT" are extensions beyond SPEC §6; see docs/METHODOLOGY.md.
-- =====================================================================
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;   -- gen_random_uuid()

-- 1. 立法委員主表 ------------------------------------------------------
CREATE TABLE IF NOT EXISTS legislators (
    legislator_id      VARCHAR(20) PRIMARY KEY,      -- '{屆}-{歷屆立法委員編號}', e.g. '11-1160'
    term               INT NOT NULL,
    name               VARCHAR(50) NOT NULL,
    party              VARCHAR(30) NOT NULL,         -- 黨籍
    is_ruling_party    BOOLEAN NOT NULL,             -- camp of the caucus (黨團), see METHODOLOGY
    constituency       VARCHAR(50),
    current_committee  VARCHAR(50),
    caucus             VARCHAR(30),                  -- EXT 黨團 (used for party-majority alignment)
    is_active          BOOLEAN DEFAULT TRUE,         -- EXT 是否離職 = 否
    left_date          DATE,                         -- EXT 離職日期
    photo_url          TEXT,                         -- EXT
    source_url         TEXT NOT NULL,                -- EXT lineage
    UNIQUE (term, name)
);

-- EXT: committee membership per session (委員會 field is "第11屆第2會期：經濟委員會")
CREATE TABLE IF NOT EXISTS legislator_committees (
    legislator_id   VARCHAR(20) REFERENCES legislators(legislator_id) ON DELETE CASCADE,
    session_id      VARCHAR(20) NOT NULL,            -- '{屆}-{會期}', e.g. '11-3'
    committee_name  VARCHAR(50) NOT NULL,
    PRIMARY KEY (legislator_id, session_id, committee_name)
);

-- EXT: committee code → name (LYAPI 委員會代號)
CREATE TABLE IF NOT EXISTS committees (
    committee_code  INT PRIMARY KEY,
    committee_name  VARCHAR(50) NOT NULL,
    committee_type  VARCHAR(30),
    source_url      TEXT NOT NULL
);

-- 2. 逐字稿與 NLP 分析表 ----------------------------------------------
CREATE TABLE IF NOT EXISTS speech_segments (
    segment_id        UUID PRIMARY KEY,
    legislator_id     VARCHAR(20) REFERENCES legislators(legislator_id),
    meeting_date      DATE NOT NULL,
    committee_name    VARCHAR(50) NOT NULL,          -- '院會' for plenary; joint meetings → names joined by '、'
    raw_text          TEXT NOT NULL,
    masked_text       TEXT,
    char_count        INT NOT NULL,
    speech_type       VARCHAR(20),                   -- 'SUBSTANTIVE' | 'RHETORIC' | 'PROCEDURAL' (final)
    citation_count    INT DEFAULT 0,
    topic_tags        VARCHAR(30)[],
    embedding         VECTOR(1024),
    source_url        TEXT NOT NULL,
    -- EXT ---------------------------------------------------------------
    session_id        VARCHAR(20),
    meet_id           VARCHAR(80),
    committee_codes   INT[],
    speech_ids        TEXT[],                        -- LYAPI 發言編號 covered by this segment
    segment_seq       INT,
    speech_type_rule  VARCHAR(20),                   -- track A result
    speech_type_model VARCHAR(20),                   -- track B result (NULL if no model configured)
    features          JSONB,                         -- track A features (audit)
    classifier_version VARCHAR(40),
    is_long_term_topic BOOLEAN DEFAULT FALSE
);
CREATE INDEX IF NOT EXISTS idx_seg_leg_session ON speech_segments (legislator_id, session_id);
CREATE INDEX IF NOT EXISTS idx_seg_meet ON speech_segments (meet_id);

-- EXT: raw speech blocks exactly as returned (pre-segmentation) for re-processing
CREATE TABLE IF NOT EXISTS speech_blocks (
    speech_id       VARCHAR(60) PRIMARY KEY,         -- 發言編號
    meet_id         VARCHAR(80),
    meet_type       VARCHAR(30),
    session_id      VARCHAR(20),
    meeting_date    DATE,
    committee_codes INT[],
    seq             INT,
    turn_seq        INT,
    speaker_name    VARCHAR(50),
    legislator_id   VARCHAR(20) REFERENCES legislators(legislator_id),
    text            TEXT NOT NULL,
    chars           INT,
    source_url      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_block_meet_turn ON speech_blocks (meet_id, turn_seq, seq);

-- 3. 法律提案表 --------------------------------------------------------
CREATE TABLE IF NOT EXISTS bills (
    bill_id          VARCHAR(50) PRIMARY KEY,        -- 議案編號
    proposer_id      VARCHAR(20) REFERENCES legislators(legislator_id),  -- first 提案人
    title            TEXT NOT NULL,
    proposal_date    DATE NOT NULL,
    status           VARCHAR(30),                    -- 議案狀態
    diff_char_ratio  FLOAT,
    is_bipartisan    BOOLEAN DEFAULT FALSE,
    source_url       TEXT NOT NULL,
    -- EXT ---------------------------------------------------------------
    term             INT,
    session_id       VARCHAR(20),
    bill_category    VARCHAR(40),                    -- 議案類別
    proposal_source  VARCHAR(30),                    -- 提案來源
    reached_review   BOOLEAN,                        -- entered substantive review (see METHODOLOGY)
    passed_third     BOOLEAN,                        -- 三讀
    flow_statuses    TEXT[],                         -- 議案流程.狀態 history
    diff_rows        INT,
    is_punctuation_only BOOLEAN
);

-- EXT: all proposers / cosigners (SPEC keeps only proposer_id)
CREATE TABLE IF NOT EXISTS bill_sponsors (
    bill_id        VARCHAR(50) REFERENCES bills(bill_id) ON DELETE CASCADE,
    legislator_id  VARCHAR(20) REFERENCES legislators(legislator_id),
    role           VARCHAR(10) NOT NULL,             -- 'proposer' | 'cosigner'
    ordinal        INT,
    PRIMARY KEY (bill_id, legislator_id, role)
);

-- 4. 記名表決表 --------------------------------------------------------
CREATE TABLE IF NOT EXISTS votes (                   -- EXT: one row per roll-call
    vote_id         VARCHAR(50) PRIMARY KEY,         -- 表決代碼
    term            INT,
    session_id      VARCHAR(20),
    meet_id         VARCHAR(80),
    vote_date       DATE,
    subject         TEXT,                            -- 表決議題
    yes_count       INT, no_count INT, abstain_count INT, present_count INT,
    announced_result TEXT,                           -- 宣布結果
    vote_margin_ratio FLOAT,
    source_url      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS vote_records (
    vote_id                    VARCHAR(50),
    legislator_id              VARCHAR(20) REFERENCES legislators(legislator_id),
    vote_date                  DATE NOT NULL,
    bill_id                    VARCHAR(50) REFERENCES bills(bill_id),
    choice                     VARCHAR(20) NOT NULL,     -- '贊成' | '反對' | '棄權' | '未投票'
    is_party_majority_aligned  BOOLEAN,
    vote_margin_ratio          FLOAT,
    source_url                 TEXT NOT NULL,
    PRIMARY KEY (vote_id, legislator_id)
);

-- 5. 政治獻金與產業對照表 (Phase 5) ------------------------------------
CREATE TABLE IF NOT EXISTS political_donations (
    donation_id        UUID PRIMARY KEY,
    legislator_id      VARCHAR(20) REFERENCES legislators(legislator_id),
    donor_name         VARCHAR(100) NOT NULL,
    donor_tax_id       VARCHAR(20),
    industry_category  VARCHAR(50),
    amount             INT NOT NULL,
    donation_date      DATE,
    source_url         TEXT NOT NULL
);

-- 6. 預計算指標快照表 --------------------------------------------------
CREATE TABLE IF NOT EXISTS legislator_metrics_snapshot (
    legislator_id               VARCHAR(20) REFERENCES legislators(legislator_id),
    session_id                  VARCHAR(20) NOT NULL,   -- '11-3' or '11-ALL'
    substance_ratio             FLOAT,
    topic_diversity_entropy     FLOAT,
    committee_focus_ratio       FLOAT,
    bill_pass_rate              FLOAT,
    party_loyalty_rate          FLOAT,
    controversial_absence_rate  FLOAT,
    pr_all_legislators          JSONB,
    pr_same_camp                JSONB,
    updated_at                  TIMESTAMP DEFAULT NOW(),
    -- EXT metrics + sample sizes ------------------------------------------
    bill_third_reading_rate     FLOAT,
    avg_diff_char_ratio         FLOAT,
    bipartisan_rate             FLOAT,
    long_term_focus_ratio       FLOAT,
    n_speech_chars              INT,
    n_substantive_chars         INT,
    n_bills                     INT,
    n_votes_cast                INT,
    n_controversial_votes       INT,
    topic_distribution          JSONB,
    PRIMARY KEY (legislator_id, session_id)
);
