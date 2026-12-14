CREATE TABLE ui_source_mappings (
    source TEXT PRIMARY KEY NOT NULL,
    batch_id INTEGER NOT NULL REFERENCES batches(id),
    revision TEXT NOT NULL CHECK (length(revision)=32 AND revision NOT GLOB '*[^0-9a-f]*'),
    version INTEGER NOT NULL CHECK (version>0)
) STRICT;
