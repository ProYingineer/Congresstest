-- Real LYAPI ids can exceed the original widths (e.g. long 會議代碼 of joint meetings).
ALTER TABLE speech_blocks   ALTER COLUMN speech_id TYPE TEXT, ALTER COLUMN meet_id TYPE TEXT,
                            ALTER COLUMN meet_type TYPE TEXT, ALTER COLUMN speaker_name TYPE TEXT;
ALTER TABLE speech_segments ALTER COLUMN meet_id TYPE TEXT, ALTER COLUMN committee_name TYPE TEXT;
ALTER TABLE votes           ALTER COLUMN meet_id TYPE TEXT, ALTER COLUMN vote_id TYPE TEXT;
ALTER TABLE vote_records    ALTER COLUMN vote_id TYPE TEXT;
ALTER TABLE bills           ALTER COLUMN bill_category TYPE TEXT, ALTER COLUMN proposal_source TYPE TEXT,
                            ALTER COLUMN status TYPE TEXT;
ALTER TABLE legislators     ALTER COLUMN constituency TYPE TEXT, ALTER COLUMN current_committee TYPE TEXT,
                            ALTER COLUMN caucus TYPE TEXT, ALTER COLUMN party TYPE TEXT;
ALTER TABLE legislator_committees ALTER COLUMN committee_name TYPE TEXT;
ALTER TABLE committees      ALTER COLUMN committee_name TYPE TEXT;
