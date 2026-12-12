ALTER TABLE input_groups ADD COLUMN exposed INTEGER NOT NULL DEFAULT 0;
ALTER TABLE input_groups ADD COLUMN retired INTEGER NOT NULL DEFAULT 0;

CREATE TABLE group_events (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES input_groups,
    batch_id INTEGER REFERENCES batches,
    item_id INTEGER REFERENCES items,
    kind TEXT NOT NULL CHECK (kind IN ('selection', 'test', 'audit', 'exposure', 'retirement', 'link')),
    detail TEXT NOT NULL
);
CREATE INDEX group_history ON group_events(group_id);

INSERT INTO group_events(group_id, batch_id, kind, detail)
SELECT DISTINCT i.group_id, b.id, 'selection', b.selection
FROM batches b JOIN fragments f ON f.batch_id = b.id JOIN items i ON i.id = f.item_id;

INSERT INTO group_events(group_id, batch_id, kind, detail)
SELECT DISTINCT i.group_id, b.id, b.split, 'import'
FROM batches b JOIN fragments f ON f.batch_id = b.id JOIN items i ON i.id = f.item_id
WHERE b.split != 'development';

CREATE VIEW item_state AS
SELECT i.id, i.group_id, i.source, i.execution_id, g.split, g.retired, g.ambiguous,
       (i.execution_id IS NULL OR NOT EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id AND field = '["input_id"]'
       ) OR EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id AND field LIKE '["steps",["anonymous",%'
       )) AS provisional,
       EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id GROUP BY field HAVING count(*) > 1
       ) AS conflicting,
       (SELECT min(first_batch) FROM facts WHERE item_id = i.id) AS created,
       (SELECT max(first_batch) FROM facts WHERE item_id = i.id) AS revision
FROM items i JOIN input_groups g ON g.id = i.group_id;
