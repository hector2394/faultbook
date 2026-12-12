CREATE TABLE batches (
    id INTEGER PRIMARY KEY,
    source TEXT NOT NULL,
    filename TEXT NOT NULL,
    file_fingerprint TEXT NOT NULL,
    adapter TEXT NOT NULL,
    mapping TEXT NOT NULL,
    mapping_fingerprint TEXT NOT NULL,
    origin TEXT,
    versions TEXT NOT NULL,
    selection TEXT NOT NULL,
    split TEXT NOT NULL CHECK (split IN ('development', 'test', 'audit')),
    UNIQUE (source, file_fingerprint, mapping_fingerprint)
);

CREATE TABLE input_groups (
    id INTEGER PRIMARY KEY,
    split TEXT NOT NULL CHECK (split IN ('development', 'test', 'audit')),
    ambiguous INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE input_keys (
    kind TEXT NOT NULL CHECK (kind IN ('id', 'content')),
    digest TEXT NOT NULL,
    group_id INTEGER NOT NULL REFERENCES input_groups,
    PRIMARY KEY (kind, digest)
);
CREATE INDEX group_keys ON input_keys(group_id, kind);

CREATE TABLE items (
    id INTEGER PRIMARY KEY,
    group_id INTEGER NOT NULL REFERENCES input_groups,
    source TEXT NOT NULL,
    execution_id TEXT,
    anonymous_location TEXT,
    CHECK ((execution_id IS NULL) != (anonymous_location IS NULL)),
    UNIQUE (source, execution_id),
    UNIQUE (source, anonymous_location)
);
CREATE INDEX group_items ON items(group_id);

CREATE TABLE fragments (
    id INTEGER PRIMARY KEY,
    batch_id INTEGER NOT NULL REFERENCES batches,
    item_id INTEGER NOT NULL REFERENCES items,
    line INTEGER NOT NULL CHECK (line > 0),
    pointer TEXT NOT NULL,
    UNIQUE (batch_id, line, pointer)
);
CREATE INDEX item_fragments ON fragments(item_id, batch_id);

CREATE TABLE facts (
    id INTEGER PRIMARY KEY,
    item_id INTEGER NOT NULL REFERENCES items,
    field TEXT NOT NULL,
    value TEXT NOT NULL,
    digest TEXT NOT NULL,
    first_batch INTEGER NOT NULL REFERENCES batches,
    UNIQUE (item_id, field, digest)
);
CREATE INDEX revisions ON facts(item_id, first_batch);

CREATE TABLE contributions (
    fragment_id INTEGER NOT NULL REFERENCES fragments,
    fact_id INTEGER NOT NULL REFERENCES facts,
    PRIMARY KEY (fragment_id, fact_id)
);
CREATE INDEX fact_sources ON contributions(fact_id);
