CREATE TABLE image_files (
    digest TEXT PRIMARY KEY,
    mime TEXT NOT NULL CHECK (mime IN ('image/png','image/jpeg','image/webp')),
    original BLOB NOT NULL
) STRICT;

CREATE TABLE image_batches (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    run TEXT NOT NULL,
    split TEXT NOT NULL CHECK (split IN ('development','test')),
    specification TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    UNIQUE (source,run)
) STRICT;

CREATE TABLE image_inputs (
    batch TEXT NOT NULL REFERENCES image_batches,
    kind TEXT NOT NULL,
    digest TEXT NOT NULL,
    PRIMARY KEY (batch,kind,digest)
) STRICT;
CREATE INDEX image_identity ON image_inputs(kind,digest);

CREATE TABLE image_items (
    id TEXT PRIMARY KEY,
    batch TEXT NOT NULL REFERENCES image_batches,
    digest TEXT REFERENCES image_files,
    evidence TEXT NOT NULL,
    assessment TEXT
) STRICT;
CREATE INDEX image_batch ON image_items(batch);

CREATE TABLE image_events (
    id INTEGER PRIMARY KEY,
    batch TEXT NOT NULL REFERENCES image_batches,
    action_json TEXT NOT NULL,
    report TEXT,
    recorded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CHECK ((json_extract(action_json,'$.kind')='reveal') = (report IS NOT NULL))
) STRICT;
CREATE INDEX image_history ON image_events(batch,id);
CREATE UNIQUE INDEX image_report ON image_events(batch) WHERE report IS NOT NULL;
