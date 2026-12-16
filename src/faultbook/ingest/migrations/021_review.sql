CREATE TABLE review_queue (
    position INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL UNIQUE REFERENCES items,
    selection TEXT NOT NULL,
    revision INTEGER NOT NULL DEFAULT 1
) STRICT;

CREATE TABLE review_events (
    id INTEGER PRIMARY KEY,
    item_id INTEGER REFERENCES items,
    reviewer TEXT NOT NULL DEFAULT 'local',
    action_json TEXT NOT NULL,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

-- Import batch numbers alone miss changes made through evidence review.
CREATE TRIGGER review_fact AFTER INSERT ON facts BEGIN
    UPDATE review_queue SET revision=revision+1 WHERE item_id=NEW.item_id;
END;
CREATE TRIGGER review_resolution AFTER INSERT ON resolutions BEGIN
    UPDATE review_queue SET revision=revision+1 WHERE item_id=NEW.item_id;
END;
CREATE TRIGGER review_input AFTER INSERT ON input_reviews BEGIN
    UPDATE review_queue SET revision=revision+1
    WHERE item_id IN (SELECT id FROM items WHERE group_id=NEW.group_id);
END;
CREATE TRIGGER review_match AFTER INSERT ON match_decisions BEGIN
    UPDATE review_queue SET revision=revision+1 WHERE item_id IN (NEW.left_id, NEW.right_id);
END;
CREATE TRIGGER review_regroup AFTER UPDATE OF group_id ON items WHEN NEW.group_id!=OLD.group_id BEGIN
    UPDATE review_queue SET revision=revision+1 WHERE item_id=NEW.id;
END;
