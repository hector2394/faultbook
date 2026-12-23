-- The plan, the order and every check result are saved before anyone sees a reserved run.
CREATE TABLE blind_tests (
    id INTEGER PRIMARY KEY,
    candidate INTEGER NOT NULL REFERENCES judge_revisions,
    plan TEXT NOT NULL,
    approvals TEXT NOT NULL,
    left_out TEXT NOT NULL,
    unusable TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'reading' CHECK (status IN ('reading','interrupted','ready')),
    report TEXT,
    started TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
) STRICT;

CREATE TABLE blind_test_items (
    test INTEGER NOT NULL REFERENCES blind_tests,
    position INTEGER NOT NULL,
    item INTEGER NOT NULL REFERENCES items,
    policy INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    result TEXT,
    opened TEXT,
    decision TEXT CHECK (decision IN ('Present','Absent','Defer')),
    PRIMARY KEY (test, position),
    CHECK (opened IS NULL OR result IS NOT NULL),
    CHECK (decision IS NULL OR opened IS NOT NULL)
) STRICT;
