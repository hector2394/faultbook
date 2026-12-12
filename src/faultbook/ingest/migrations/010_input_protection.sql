-- A possible input shares reservations without deciding that two executions match.
CREATE TABLE input_reservations (
    digest TEXT PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items
);
CREATE INDEX batch_inputs ON facts(first_batch)
WHERE field = '["input"]' OR field GLOB '*"parts","gen_ai.input.messages"]';

-- Every run must have one known execution, one input ID and the same complete input.
CREATE VIEW input_aliases AS
SELECT i.group_id FROM items i
LEFT JOIN active_inputs a ON a.item_id=i.id AND a.field='["input"]'
LEFT JOIN active_inputs k ON k.item_id=i.id AND k.field='["input_id"]'
GROUP BY i.group_id
HAVING count(*)=count(DISTINCT i.id) AND count(*)=count(i.execution_id)
    AND count(*)=count(k.id) AND count(*)=count(a.id)
    AND count(DISTINCT a.value)=1 AND min(a.value)!='null';

DROP VIEW disputed_inputs;
CREATE VIEW disputed_inputs AS
SELECT group_id FROM active_inputs
GROUP BY group_id,field HAVING count(DISTINCT value)>1 AND (
    (field='["input_id"]' AND group_id NOT IN (SELECT group_id FROM input_aliases))
    OR (field='["input"]' AND group_id NOT IN (SELECT group_id FROM current_input_reviews))
);
