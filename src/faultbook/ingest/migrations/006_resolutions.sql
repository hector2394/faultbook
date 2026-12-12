DROP VIEW item_state;
DROP VIEW effective_facts;

-- Keep every observation, but compare a bare error only until its detail arrives.
CREATE VIEW effective_facts AS
SELECT f.id, f.value, f.item_id, f.field, f.first_batch
FROM facts f
WHERE NOT (
    (f.field = '["outcome"]' OR (
        f.field LIKE '["steps",%,"outcome"]' AND json_array_length(f.field) = 3
    ))
    AND f.value IN ('{"state":"error","truncated":false}', '{"state":"error","truncated":true}')
    AND EXISTS (
        SELECT 1 FROM facts detail
        WHERE detail.item_id = f.item_id AND detail.field = f.field
        AND json_extract(detail.value, '$.state') = 'error'
        AND json_extract(detail.value, '$.truncated') = json_extract(f.value, '$.truncated')
        AND json_type(detail.value, '$.value') IS NOT NULL
    )
);

CREATE TABLE resolutions (
    item_id INTEGER NOT NULL REFERENCES items,
    revision INTEGER NOT NULL REFERENCES batches,
    field TEXT NOT NULL,
    fact_id INTEGER NOT NULL REFERENCES facts,
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    PRIMARY KEY (item_id, revision, field)
);

CREATE VIEW unresolved_fields AS
SELECT f.item_id, f.field
FROM effective_facts f
WHERE NOT EXISTS (
    SELECT 1 FROM resolutions r
    WHERE r.item_id = f.item_id AND r.field = f.field
      AND r.revision = (SELECT max(first_batch) FROM facts WHERE item_id = f.item_id)
)
GROUP BY f.item_id, f.field HAVING count(*) > 1;

CREATE VIEW item_state AS
SELECT i.id, i.group_id, i.source, i.execution_id, g.split, g.retired, g.ambiguous,
       (i.execution_id IS NULL OR NOT EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id AND field = '["input_id"]'
       ) OR EXISTS (
           SELECT 1 FROM facts WHERE item_id = i.id AND field LIKE '["steps",["anonymous",%'
       )) AS provisional,
       EXISTS (
           SELECT 1 FROM unresolved_fields WHERE item_id = i.id
       ) AS conflicting,
       (SELECT min(first_batch) FROM facts WHERE item_id = i.id) AS created,
       (SELECT max(first_batch) FROM effective_facts WHERE item_id = i.id) AS effective_revision,
       (SELECT max(first_batch) FROM facts WHERE item_id = i.id) AS revision
FROM items i JOIN input_groups g ON g.id = i.group_id;
