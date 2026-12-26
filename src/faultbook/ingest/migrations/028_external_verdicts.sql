-- Grades must never become evidence facts, conflicts or field choices.
CREATE TABLE external_reviews (
    id INTEGER PRIMARY KEY,
    blind_labels TEXT NOT NULL
) STRICT;

CREATE TABLE external_verdicts (
    batch INTEGER NOT NULL REFERENCES batches,
    item INTEGER NOT NULL REFERENCES items,
    passed INTEGER CHECK (passed IN (0,1)),
    error TEXT,
    version TEXT,
    review INTEGER REFERENCES external_reviews,
    PRIMARY KEY (batch,item)
) STRICT;
