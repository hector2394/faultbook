-- Grouping within each item lets SQLite skip every other execution.
DROP VIEW item_state;
CREATE VIEW item_state AS
SELECT i.id, i.group_id, i.source, i.execution_id, g.split, g.retired, g.ambiguous,
       (i.execution_id IS NULL OR NOT EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id AND field = '["input_id"]'
       ) OR EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id AND field LIKE '["steps",["anonymous",%'
       )) AS provisional,
       EXISTS (
           SELECT 1 FROM effective_facts f WHERE f.item_id = i.id AND NOT EXISTS (
               SELECT 1 FROM current_resolutions r
               WHERE r.item_id = f.item_id AND r.field = f.field
           )
           GROUP BY f.field HAVING count(*) > 1
       ) AS conflicting,
       (SELECT min(first_batch) FROM facts WHERE item_id = i.id) AS created,
       (SELECT max(first_batch) FROM effective_facts WHERE item_id = i.id) AS effective_revision,
       (SELECT max(first_batch) FROM facts WHERE item_id = i.id) AS revision
FROM items i JOIN input_groups g ON g.id = i.group_id;
