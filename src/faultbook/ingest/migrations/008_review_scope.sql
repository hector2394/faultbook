CREATE TABLE submissions (
    id INTEGER PRIMARY KEY,
    accepted INTEGER NOT NULL CHECK(accepted IN (0,1))
);

-- Two distinct observations from one export cannot become one through a third file.
CREATE VIEW independent_rows AS
SELECT a.item_id AS candidate, b.item_id AS other
FROM fragments a JOIN batches x ON x.id=a.batch_id
JOIN batches y ON y.source=x.source AND y.file_fingerprint=x.file_fingerprint
JOIN fragments b ON b.batch_id=y.id
WHERE a.item_id != b.item_id AND (
    x.id=y.id OR (x.line_delimited AND y.line_delimited AND a.line != b.line)
);

CREATE VIEW replay_links AS
WITH RECURSIVE linked(start,peer) AS (
    SELECT left_id,left_id FROM current_matches WHERE decision='replay'
    UNION
    SELECT right_id,right_id FROM current_matches WHERE decision='replay'
    UNION
    SELECT l.start, CASE WHEN m.left_id=l.peer THEN m.right_id ELSE m.left_id END
    FROM linked l JOIN current_matches m ON l.peer IN (m.left_id,m.right_id)
    WHERE m.decision='replay'
)
SELECT start,peer FROM linked;

-- Retain historical choices but withdraw invalid replay chains on upgrade.
CREATE TEMP TABLE invalidated_matches (id INTEGER PRIMARY KEY);
INSERT INTO invalidated_matches
SELECT m.id FROM current_matches m
WHERE m.decision='replay' AND m.left_id IN (
    SELECT l.start FROM replay_links l JOIN replay_links p ON p.start=l.start
    JOIN independent_rows r ON r.candidate=l.peer AND r.other=p.peer
);

-- Keep v7 snapshots intact while allowing a new decision at the same revision.
ALTER TABLE match_decisions RENAME TO original_match_decisions;
ALTER TABLE shown_matches RENAME TO original_shown_matches;
CREATE TABLE match_decisions (
    id INTEGER PRIMARY KEY,
    left_id INTEGER NOT NULL REFERENCES items,
    right_id INTEGER NOT NULL REFERENCES items,
    left_revision INTEGER NOT NULL REFERENCES batches,
    right_revision INTEGER NOT NULL REFERENCES batches,
    decision TEXT NOT NULL CHECK (decision IN ('replay','separate')),
    reason TEXT NOT NULL CHECK (length(trim(reason)) > 0),
    withdrawn INTEGER NOT NULL DEFAULT 0 CHECK(withdrawn IN (0,1)),
    CHECK (left_id < right_id)
);
CREATE UNIQUE INDEX active_review
ON match_decisions(left_id,right_id,left_revision,right_revision) WHERE NOT withdrawn;
CREATE INDEX review_right ON match_decisions(right_id);
CREATE TABLE shown_matches (
    event_id INTEGER REFERENCES exposure_context,
    match_id INTEGER REFERENCES match_decisions,
    PRIMARY KEY (event_id, match_id)
);

INSERT INTO match_decisions SELECT *, id IN invalidated_matches FROM original_match_decisions;
INSERT INTO shown_matches SELECT * FROM original_shown_matches;

DROP VIEW current_matches;
CREATE VIEW current_matches AS
SELECT m.* FROM match_decisions m
JOIN items a ON a.id = m.left_id JOIN input_groups ga ON a.group_id = ga.id
JOIN items b ON b.id = m.right_id JOIN input_groups gb ON b.group_id = gb.id
WHERE NOT m.withdrawn AND ga.split = 'development' AND gb.split = 'development'
AND NOT EXISTS (
    SELECT 1 FROM effective_facts f WHERE f.item_id = a.id AND f.first_batch > m.left_revision
      AND f.field NOT LIKE '["metadata",%'
)
AND NOT EXISTS (
    SELECT 1 FROM effective_facts f WHERE f.item_id = b.id AND f.first_batch > m.right_revision
      AND f.field NOT LIKE '["metadata",%'
);


-- Scan peers in insertion order, independent of the lexical order of file digests.
CREATE INDEX source_peers ON items(group_id,source);
DROP VIEW possible_matches;
CREATE VIEW possible_matches AS
SELECT i.id AS candidate, peer.id AS other
FROM items i JOIN input_groups own ON own.id = i.group_id
JOIN input_groups g ON g.policy_id = own.policy_id
JOIN items peer INDEXED BY source_peers ON peer.group_id = g.id AND peer.source = i.source
WHERE own.ambiguous AND g.ambiguous AND peer.id != i.id
AND (own.policy_id,i.source) IN (
    SELECT shared.policy_id,obs.source FROM input_groups shared
    JOIN items obs ON obs.group_id=shared.id JOIN fragments loc ON loc.item_id=obs.id
    WHERE shared.ambiguous GROUP BY shared.policy_id,obs.source
    HAVING min(loc.batch_id) != max(loc.batch_id)
)
AND NOT EXISTS (
    SELECT 1 FROM independent_rows WHERE candidate=i.id AND other=peer.id
)
AND EXISTS (
    SELECT 1 FROM fragments a JOIN batches x ON x.id=a.batch_id
    JOIN fragments b ON b.item_id=peer.id JOIN batches y ON y.id=b.batch_id
    WHERE a.item_id=i.id AND x.id != y.id AND (
        x.file_fingerprint=y.file_fingerprint
        OR (i.execution_id IS NULL AND i.id NOT IN identified_replays)
        OR (peer.execution_id IS NULL AND peer.id NOT IN identified_replays)
    )
);

-- Resolve only when active input observations agree across the whole group.
CREATE VIEW disputed_inputs AS
SELECT i.group_id FROM items i JOIN facts f ON f.item_id=i.id
LEFT JOIN current_resolutions r ON r.item_id=i.id AND r.field=f.field
WHERE f.field IN ('["input"]','["input_id"]') AND (r.fact_id IS NULL OR r.fact_id=f.id)
GROUP BY i.group_id,f.field HAVING count(DISTINCT f.value)>1;

DROP VIEW reviewed_items;
CREATE VIEW reviewed_items AS
SELECT i.*, CASE WHEN NOT ambiguous THEN 0
    ELSE EXISTS (
        SELECT 1 FROM disputed_inputs WHERE group_id=i.group_id
    ) OR EXISTS (
        SELECT 1 FROM possible_matches p WHERE p.candidate = i.id
          AND NOT EXISTS (
            SELECT 1 FROM current_matches m
            WHERE m.left_id = min(i.id, p.other) AND m.right_id = max(i.id, p.other)
          )
    ) END AS needs_confirmation
FROM item_state i;
