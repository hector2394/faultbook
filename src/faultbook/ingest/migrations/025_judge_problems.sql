-- A stopped judge says why, so the reader can fix it and continue.
ALTER TABLE judge_runs ADD COLUMN problem TEXT;
ALTER TABLE blind_tests ADD COLUMN problem TEXT;
