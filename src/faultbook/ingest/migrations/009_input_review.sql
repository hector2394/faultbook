CREATE TABLE input_reviews (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES group_ids,
    selected INTEGER NOT NULL REFERENCES facts,
    reason TEXT NOT NULL CHECK(length(trim(reason))>0)
);
CREATE INDEX input_review_group ON input_reviews(group_id, id);
CREATE TABLE reviewed_inputs (
    review_id INTEGER REFERENCES input_reviews,
    fact_id INTEGER REFERENCES facts,
    PRIMARY KEY (review_id, fact_id)
);
ALTER TABLE exposure_context ADD COLUMN input_review INTEGER REFERENCES input_reviews;

CREATE VIEW active_inputs AS
SELECT i.group_id,f.id,f.item_id,f.field,f.value,f.first_batch
FROM items i JOIN facts f ON f.item_id=i.id
LEFT JOIN current_resolutions r ON r.item_id=i.id AND r.field=f.field
WHERE f.field IN ('["input"]','["input_id"]') AND (r.fact_id IS NULL OR r.fact_id=f.id);

-- A review covers only the input observations the reviewer actually saw.
CREATE VIEW current_input_reviews AS
SELECT r.* FROM input_reviews r
WHERE r.id=(SELECT max(id) FROM input_reviews WHERE group_id=r.group_id)
AND EXISTS (SELECT 1 FROM active_inputs WHERE group_id=r.group_id AND id=r.selected)
AND NOT EXISTS (
    SELECT 1 FROM active_inputs f WHERE f.group_id=r.group_id
    AND NOT EXISTS (
        SELECT 1 FROM reviewed_inputs s WHERE s.review_id=r.id AND s.fact_id=f.id
    )
);

DROP VIEW disputed_inputs;
CREATE VIEW disputed_inputs AS
SELECT group_id FROM active_inputs
GROUP BY group_id,field HAVING count(DISTINCT value)>1
AND (field='["input_id"]' OR group_id NOT IN (SELECT group_id FROM current_input_reviews));
