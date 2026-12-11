-- =====================================================================
-- 002_lineage.sql — ELT evidence store index.
-- Every raw API response / PDF is written unmodified to object storage
-- (local ./data/raw or S3/R2) BEFORE any transformation. This table is
-- the index: which URL, when, sha256 of the exact bytes, where stored.
-- =====================================================================
CREATE TABLE IF NOT EXISTS raw_archive (
    archive_id   BIGSERIAL PRIMARY KEY,
    source       VARCHAR(30) NOT NULL,          -- 'lyapi' | 'cy' | 'cec' | 'gcis'
    request_url  TEXT NOT NULL,
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    http_status  INT,
    sha256       CHAR(64) NOT NULL,
    bytes        INT,
    object_key   TEXT NOT NULL                  -- e.g. lyapi/2026-12-11/<sha256>.json.gz
);
CREATE INDEX IF NOT EXISTS idx_raw_url ON raw_archive (request_url);
CREATE INDEX IF NOT EXISTS idx_raw_sha ON raw_archive (sha256);

CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id       BIGSERIAL PRIMARY KEY,
    step         VARCHAR(40) NOT NULL,
    started_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    finished_at  TIMESTAMPTZ,
    params       JSONB,
    stats        JSONB,
    git_sha      VARCHAR(40)
);

CREATE TABLE IF NOT EXISTS schema_migrations (
    filename   TEXT PRIMARY KEY,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
