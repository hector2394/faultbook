ALTER TABLE blind_tests ADD COLUMN comparison INTEGER REFERENCES judge_revisions CHECK (comparison != candidate);
ALTER TABLE blind_tests ADD COLUMN comparison_report TEXT;
ALTER TABLE blind_tests ADD COLUMN spent INTEGER NOT NULL DEFAULT 0 CHECK (spent >= 0);
ALTER TABLE blind_tests ADD COLUMN comparison_spent INTEGER NOT NULL DEFAULT 0 CHECK (comparison_spent >= 0);
ALTER TABLE blind_test_items ADD COLUMN comparison_result TEXT;
ALTER TABLE blind_tests ADD COLUMN pending_call INTEGER;
ALTER TABLE blind_tests ADD COLUMN comparison_pending_call INTEGER;
