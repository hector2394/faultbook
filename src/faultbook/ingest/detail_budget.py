import sqlite3

# Charge the rows and text that detail materialization can read, including history.
_DETAIL_SIZE = """
WITH bytes(size) AS (
    SELECT length(CAST(source AS BLOB)) + coalesce(length(CAST(execution_id AS BLOB)),0)
        FROM items WHERE id = :item
    UNION ALL
    SELECT length(CAST(field AS BLOB)) + length(CAST(value AS BLOB))
        FROM facts WHERE item_id = :item
    UNION ALL
    SELECT 16 FROM contributions c JOIN facts f ON c.fact_id = f.id WHERE f.item_id = :item
    UNION ALL
    SELECT length(CAST(f.field AS BLOB)) + length(CAST(f.value AS BLOB))
        + length(CAST(r.reason AS BLOB))
        FROM resolutions r JOIN facts f ON f.id = r.fact_id WHERE r.item_id = :item
    UNION ALL
    SELECT length(CAST(reason AS BLOB))
        FROM match_decisions WHERE left_id = :item OR right_id = :item
    UNION ALL
    SELECT length(CAST(f.value AS BLOB)) + length(CAST(r.reason AS BLOB))
        FROM input_reviews r JOIN facts f ON r.selected = f.id JOIN items i ON i.id = f.item_id
        WHERE i.group_id = :group
    LIMIT :rows_plus_one
)
SELECT count(*), coalesce(sum(size),0) FROM bytes
"""


class DetailUnavailable(ValueError):
    """The authorized item exceeds the local browser's detail budget."""


def enforce_detail_budget(
    db: sqlite3.Connection, item: int, group: int, *, max_rows: int, max_bytes: int
) -> None:
    rows, size = db.execute(
        _DETAIL_SIZE, {"item": item, "group": group, "rows_plus_one": max_rows + 1}
    ).fetchone()
    if rows > max_rows or size > max_bytes:
        raise DetailUnavailable("Item evidence exceeds the detail budget")
