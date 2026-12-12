ALTER TABLE batches ADD COLUMN line_delimited INTEGER NOT NULL DEFAULT 0
    CHECK (line_delimited IN (0, 1));

-- Older policy links could copy the flag without recording a local event.
INSERT INTO group_events(group_id, kind, detail)
SELECT g.id, 'retirement', 'retired before migration'
FROM input_groups g
WHERE g.retired AND NOT EXISTS (
    SELECT 1 FROM group_events e WHERE e.group_id = g.id AND e.kind = 'retirement'
);
