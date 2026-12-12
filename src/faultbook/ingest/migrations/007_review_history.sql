-- Only an effective change to the chosen field invalidates its decision.
CREATE VIEW current_resolutions AS
SELECT r.* FROM resolutions r JOIN effective_facts f ON f.id = r.fact_id
WHERE r.revision = (
    SELECT max(candidate.revision) FROM resolutions candidate
    WHERE candidate.item_id = r.item_id AND candidate.field = r.field
) AND NOT EXISTS (
    SELECT 1 FROM effective_facts newer WHERE newer.item_id = r.item_id
    AND newer.field = r.field AND newer.first_batch > r.revision
);

DROP VIEW unresolved_fields;
CREATE VIEW unresolved_fields AS
SELECT f.item_id, f.field FROM effective_facts f
WHERE NOT EXISTS (
    SELECT 1 FROM current_resolutions r WHERE r.item_id = f.item_id AND r.field = f.field
)
GROUP BY f.item_id, f.field HAVING count(*) > 1;

CREATE TABLE exposure_context (
    event_id INTEGER PRIMARY KEY REFERENCES group_events,
    revision INTEGER NOT NULL REFERENCES batches,
    legacy INTEGER NOT NULL,
    uncertain INTEGER NOT NULL
);
CREATE TABLE shown_resolutions (
    event_id INTEGER REFERENCES exposure_context,
    item_id INTEGER NOT NULL,
    revision INTEGER NOT NULL,
    field TEXT NOT NULL,
    PRIMARY KEY (event_id, field),
    FOREIGN KEY (item_id, revision, field) REFERENCES resolutions
);

-- A selection proves the batch was present before that read. Keep the original pointer.
INSERT INTO exposure_context
SELECT e.id, max(e.batch_id, coalesce((
    SELECT max(f.first_batch) FROM facts f WHERE f.item_id = e.item_id
    AND EXISTS (
        SELECT 1 FROM group_events s WHERE s.kind = 'selection' AND s.group_id = e.group_id
        AND s.batch_id = f.first_batch AND s.id < e.id
    )
), e.batch_id)), 1, EXISTS (
    SELECT 1 FROM facts f WHERE f.item_id = e.item_id AND f.first_batch > e.batch_id
    AND NOT EXISTS (
        SELECT 1 FROM group_events s WHERE s.kind = 'selection' AND s.group_id = e.group_id
        AND s.batch_id = f.first_batch
    )
)
FROM group_events e WHERE e.kind = 'exposure' AND e.batch_id IS NOT NULL;

CREATE TABLE match_decisions (
    id INTEGER PRIMARY KEY,
    left_id INTEGER NOT NULL REFERENCES items,
    right_id INTEGER NOT NULL REFERENCES items,
    left_revision INTEGER NOT NULL REFERENCES batches,
    right_revision INTEGER NOT NULL REFERENCES batches,
    decision TEXT NOT NULL CHECK (decision IN ('replay','separate')),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    CHECK (left_id < right_id),
    UNIQUE (left_id, right_id, left_revision, right_revision)
);
CREATE INDEX match_right ON match_decisions(right_id);
CREATE TABLE shown_matches (
    event_id INTEGER REFERENCES exposure_context,
    match_id INTEGER REFERENCES match_decisions,
    PRIMARY KEY (event_id, match_id)
);

CREATE VIEW current_matches AS
SELECT m.* FROM match_decisions m
JOIN items a ON a.id = m.left_id JOIN input_groups ga ON a.group_id = ga.id
JOIN items b ON b.id = m.right_id JOIN input_groups gb ON b.group_id = gb.id
WHERE ga.split = 'development' AND gb.split = 'development'
AND NOT EXISTS (
    SELECT 1 FROM effective_facts f WHERE f.item_id = a.id AND f.first_batch > m.left_revision
      AND f.field NOT LIKE '["metadata",%'
)
AND NOT EXISTS (
    SELECT 1 FROM effective_facts f WHERE f.item_id = b.id AND f.first_batch > m.right_revision
      AND f.field NOT LIKE '["metadata",%'
);

-- A confirmed link to a known run identifies an anonymous observation for later comparisons.
CREATE VIEW identified_replays AS
WITH RECURSIVE linked(id) AS (
    SELECT id FROM items WHERE execution_id IS NOT NULL
    UNION
    SELECT CASE WHEN m.left_id = l.id THEN m.right_id ELSE m.left_id END
    FROM linked l JOIN current_matches m ON l.id IN (m.left_id, m.right_id)
    WHERE m.decision = 'replay'
)
SELECT id FROM linked;

-- Compare executions within one source even when reservations span several sources.
CREATE VIEW possible_matches AS
SELECT i.id AS candidate, peer.id AS other
FROM items i JOIN input_groups own ON own.id = i.group_id
JOIN input_groups g ON g.policy_id = own.policy_id
JOIN items peer ON peer.group_id = g.id AND peer.source = i.source
WHERE peer.id != i.id AND own.ambiguous AND g.ambiguous
AND (
    (i.execution_id IS NULL AND i.id NOT IN identified_replays)
    OR (peer.execution_id IS NULL AND peer.id NOT IN identified_replays)
    OR EXISTS (
        SELECT 1 FROM fragments a JOIN batches x ON x.id = a.batch_id
        JOIN batches y ON y.source = x.source AND y.file_fingerprint = x.file_fingerprint
        JOIN fragments b ON b.batch_id = y.id
        WHERE a.item_id = i.id AND b.item_id = peer.id AND x.id != y.id
          AND (NOT x.line_delimited OR NOT y.line_delimited OR a.line = b.line)
    )
);

CREATE VIEW reviewed_items AS
SELECT i.*, CASE WHEN NOT ambiguous THEN 0
    ELSE EXISTS (
        SELECT 1 FROM input_keys WHERE group_id = i.group_id GROUP BY kind HAVING count(*) > 1
    ) OR EXISTS (
        SELECT 1 FROM possible_matches p WHERE p.candidate = i.id
          AND NOT EXISTS (
            SELECT 1 FROM current_matches m
            WHERE m.left_id = min(i.id, p.other) AND m.right_id = max(i.id, p.other)
          )
    ) END AS needs_confirmation
FROM item_state i;
