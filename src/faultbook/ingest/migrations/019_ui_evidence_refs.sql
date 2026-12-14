CREATE TABLE ui_item_keys (
    item_id INTEGER PRIMARY KEY REFERENCES items(id),
    key TEXT UNIQUE NOT NULL CHECK(length(key)=32 AND key NOT GLOB '*[^0-9a-f]*')
) STRICT;
INSERT INTO ui_item_keys SELECT id,lower(hex(randomblob(16))) FROM items;
CREATE TRIGGER ui_key_on_new_item AFTER INSERT ON items BEGIN
    INSERT INTO ui_item_keys VALUES(NEW.id, lower(hex(randomblob(16))));
END;

CREATE TABLE ui_history_keys (
    item_id INTEGER NOT NULL REFERENCES items(id),
    provenance_id INTEGER NOT NULL REFERENCES batch_history(id),
    key TEXT UNIQUE NOT NULL CHECK(length(key)=32 AND key NOT GLOB '*[^0-9a-f]*'),
    PRIMARY KEY (item_id,provenance_id)
) STRICT;
