import sqlite3
from typing import LiteralString


def _bytes(column: LiteralString) -> str:
    # SQLite 3.43 can measure a text column without loading its contents.
    if sqlite3.sqlite_version_info >= (3, 43, 0):
        return f"octet_length({column})"
    return f"length(CAST({column} AS BLOB))"


# Charge the rows and text that detail materialization can read, including history.
_DETAIL_SIZE = f"""
WITH bytes(size) AS (
    SELECT {_bytes("source")} + coalesce({_bytes("execution_id")},0)
        FROM items WHERE id = :item
    UNION ALL
    SELECT {_bytes("field")} + {_bytes("value")}
        FROM facts WHERE item_id = :item
    UNION ALL
    SELECT 16 FROM contributions c JOIN facts f ON c.fact_id = f.id WHERE f.item_id = :item
    UNION ALL
    SELECT {_bytes("f.field")} + {_bytes("f.value")} + {_bytes("r.reason")}
        FROM resolutions r JOIN facts f ON f.id = r.fact_id WHERE r.item_id = :item
    UNION ALL
    SELECT {_bytes("reason")}
        FROM match_decisions WHERE left_id = :item OR right_id = :item
    UNION ALL
    SELECT {_bytes("f.value")} + {_bytes("r.reason")}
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
