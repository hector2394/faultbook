CREATE TABLE judge_revisions (
    id INTEGER PRIMARY KEY,
    mode INTEGER NOT NULL REFERENCES review_events,
    snapshot TEXT NOT NULL,
    reason TEXT NOT NULL,
    frozen TEXT
) STRICT;

CREATE TABLE judge_runs (
    id INTEGER PRIMARY KEY,
    candidate INTEGER NOT NULL REFERENCES judge_revisions,
    status TEXT NOT NULL CHECK (status IN ('running','complete','interrupted')),
    started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE judge_results (
    run INTEGER NOT NULL REFERENCES judge_runs,
    item INTEGER NOT NULL REFERENCES items,
    revision INTEGER NOT NULL,
    result TEXT,
    blind_labels TEXT,
    revealed TEXT,
    PRIMARY KEY (run,item)
) STRICT;
