CREATE TABLE IF NOT EXISTS ui_import_launch (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    launch_id TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS ui_import_receipts (
    id TEXT PRIMARY KEY NOT NULL,
    launch_id TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'awaiting_file','receiving','needs_mapping','validating_mapping','ready',
        'committing','interrupted','expired','rejected','complete'
    )),
    format TEXT CHECK (format IN ('jsonl','otlp')),
    rows INTEGER NOT NULL CHECK (rows >= 0),
    errors TEXT NOT NULL,
    summary TEXT,
    CHECK ((status = 'complete') = (summary IS NOT NULL))
) STRICT;
CREATE INDEX IF NOT EXISTS ui_import_receipts_status ON ui_import_receipts(status);

