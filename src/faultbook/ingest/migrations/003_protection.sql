CREATE TABLE batch_history (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER NOT NULL REFERENCES batches,
    origin TEXT,
    versions TEXT NOT NULL,
    selection TEXT NOT NULL,
    split TEXT NOT NULL CHECK (split IN ('development', 'test', 'audit'))
);
CREATE INDEX provenance ON batch_history(batch_id, id);
INSERT INTO batch_history(batch_id, origin, versions, selection, split)
SELECT id, origin, versions, selection, split FROM batches;

-- Retain issued IDs even after the corresponding groups are combined.
CREATE TABLE group_ids (
    id INTEGER PRIMARY KEY,
    merged_into INTEGER REFERENCES input_groups
);
CREATE INDEX merged_groups ON group_ids(merged_into);
INSERT INTO group_ids(id) SELECT id FROM input_groups;
INSERT INTO group_ids(id, merged_into)
SELECT CAST(detail AS INTEGER), group_id FROM group_events WHERE kind = 'link'
ON CONFLICT(id) DO NOTHING;

ALTER TABLE input_groups ADD COLUMN policy_id INTEGER REFERENCES group_ids;
UPDATE input_groups SET policy_id = id;
CREATE INDEX shared_policy ON input_groups(policy_id);
