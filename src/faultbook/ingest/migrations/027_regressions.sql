CREATE TABLE regression_pairs (
    id TEXT PRIMARY KEY,
    failure INTEGER NOT NULL REFERENCES review_events,
    contrast INTEGER NOT NULL REFERENCES review_events,
    UNIQUE (failure, contrast),
    CHECK (failure != contrast)
) STRICT;

CREATE TABLE regression_rules (
    pair TEXT NOT NULL REFERENCES regression_pairs,
    revision INTEGER NOT NULL CHECK (revision > 0),
    rule TEXT NOT NULL,
    PRIMARY KEY (pair, revision)
) STRICT;

CREATE TABLE regression_checks (
    id INTEGER PRIMARY KEY,
    pair TEXT NOT NULL,
    revision INTEGER NOT NULL,
    batch INTEGER NOT NULL REFERENCES batches,
    failure INTEGER NOT NULL REFERENCES items,
    contrast INTEGER NOT NULL REFERENCES items,
    failure_revision INTEGER NOT NULL,
    contrast_revision INTEGER NOT NULL,
    repair TEXT NOT NULL CHECK (repair IN ('Pass', 'Fail', 'Defer')),
    preserve TEXT NOT NULL CHECK (preserve IN ('Pass', 'Fail', 'Defer')),
    FOREIGN KEY (pair, revision) REFERENCES regression_rules,
    CHECK (failure != contrast)
) STRICT;
CREATE INDEX checks_by_pair ON regression_checks(pair, revision, batch, id);
