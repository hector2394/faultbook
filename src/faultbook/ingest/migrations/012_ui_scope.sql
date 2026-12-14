CREATE TABLE IF NOT EXISTS ui_scope (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    scope TEXT NOT NULL CHECK (length(scope) = 32 AND scope NOT GLOB '*[^a-f0-9]*')
) STRICT;

INSERT INTO ui_scope(singleton, scope) VALUES (1, lower(hex(randomblob(16))))
ON CONFLICT(singleton) DO NOTHING;
