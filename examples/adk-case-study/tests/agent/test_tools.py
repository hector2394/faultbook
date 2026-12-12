import json
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent.tools import AnalystTools
from dataset.warehouse import Indicator, QueryLimits, Warehouse, open_read_only


@pytest.fixture
def tools(db_path: Path) -> Iterator[AnalystTools]:
    connection = open_read_only(db_path)
    yield AnalystTools(Warehouse(connection, db_path))
    connection.close()


def test_run_sql_returns_rows(tools: AnalystTools) -> None:
    result = tools.run_sql("SELECT country, co2 FROM emissions WHERE year = 2021 ORDER BY co2 DESC")

    assert result["columns"] == ["country", "co2"]
    assert result["rows"][0] == ["World", 37123.9]
    assert result["row_count"] == 3


def test_run_sql_returns_only_json_values(tools: AnalystTools) -> None:
    result = tools.run_sql("SELECT 1.5 AS ratio, DATE '2024-01-02' AS day, [2.5, 3.5] AS pair")

    assert json.loads(json.dumps(result))["rows"] == [[1.5, "2024-01-02", [2.5, 3.5]]]


def test_run_sql_reports_invalid_sql_as_error(tools: AnalystTools) -> None:
    assert "error" in tools.run_sql("SELEC co2 FROM emissions")
    assert "error" in tools.run_sql("SELECT no_such_column FROM emissions")


def test_lookup_errors_do_not_echo_diagnostics_or_arguments(
    tools: AnalystTools, caplog: pytest.LogCaptureFixture
) -> None:
    marker = "diagnostic_marker"
    errors = [
        tools.run_sql(f"SELECT {marker} FROM emissions"),
        tools.describe_table(marker),
        tools.get_country_series("Germany", marker),
    ]

    for result in errors:
        assert result["error"]
        assert marker not in result["error"]
    assert marker not in caplog.text


def test_run_sql_rejects_a_wide_result_even_with_one_row(tools: AnalystTools) -> None:
    result = tools.run_sql("SELECT repeat('x', 8192) AS value")

    assert "smaller" in result["error"]
    assert "rows" not in result
    assert tools.run_sql("SELECT 1")["rows"] == [[1]]


@pytest.mark.parametrize(
    "query",
    [
        "DROP TABLE emissions",
        "SELECT 1; DELETE FROM emissions",
        "SET threads = 1",
        "SELECT 1; SELECT 2",
        "SELECT * FROM read_csv('/etc/hosts')",
    ],
)
def test_run_sql_refuses_anything_but_one_read_of_the_tables(
    tools: AnalystTools, query: str
) -> None:
    assert "error" in tools.run_sql(query)
    assert tools.run_sql("SELECT count(*) FROM emissions")["rows"] == [[4]]


def test_run_sql_returns_an_empty_result_as_data(tools: AnalystTools) -> None:
    result = tools.run_sql("SELECT co2 FROM emissions WHERE country = 'Germny'")

    assert "error" not in result
    assert result["rows"] == []
    assert result["row_count"] == 0


def test_describe_table_reports_unknown_table(tools: AnalystTools) -> None:
    assert "error" in tools.describe_table("countries")
    assert tools.describe_table("emissions")["row_count"] == 4


def test_country_series_reports_unknown_indicator(tools: AnalystTools) -> None:
    assert "error" in tools.get_country_series("Germany", "carbon")


def test_country_series_returns_empty_points_for_unknown_country(tools: AnalystTools) -> None:
    result = tools.get_country_series("Germny", "co2")

    assert "error" not in result
    assert result["points"] == []


def test_country_series_filters_years(tools: AnalystTools) -> None:
    result = tools.get_country_series("Germany", "co2", start_year=2021)

    assert result["points"] == [{"year": 2021, "value": 677.6}]
    assert result["unit"] == "million tonnes (Mt)"
    assert "error" in tools.get_country_series("Germany", "co2", start_year=2022, end_year=2020)


def test_search_indicators_matches_every_word(tools: AnalystTools) -> None:
    names = [i["name"] for i in tools.search_indicators("co2 capita")["indicators"]]

    assert names == ["co2_per_capita"]
    assert tools.search_indicators("methane")["indicators"] == []


def test_series_returns_units_with_one_indicator_lookup(db_path: Path) -> None:
    class CountingWarehouse(Warehouse):
        lookups = 0

        def find_indicator(self, name: str) -> Indicator | None:
            self.lookups += 1
            return super().find_indicator(name)

    with open_read_only(db_path) as connection:
        warehouse = CountingWarehouse(connection, db_path)
        result = AnalystTools(warehouse).get_country_series("Germany", "co2")
        assert result["unit"] == "million tonnes (Mt)"
        assert result["count"] == 2
        assert warehouse.lookups == 1


def test_sql_error_does_not_forward_raw_database_diagnostic(tools: AnalystTools) -> None:
    result = tools.run_sql("SELECT private_marker FROM emissions")
    assert "SQL error" in result["error"]
    assert "private_marker" not in result["error"]


def test_sql_limits_serialized_result_size(db_path: Path) -> None:
    with open_read_only(db_path) as connection:
        tools = AnalystTools(Warehouse(connection, db_path, QueryLimits(result_bytes=128)))
        assert "error" in tools.run_sql("SELECT repeat('x', 256)")
        assert "error" in tools.run_sql("SELECT repeat('x', 80) AS cell")
        assert tools.run_sql("SELECT 1")["rows"] == [[1]]


def test_sql_timeout_is_per_query(db_path: Path) -> None:
    with open_read_only(db_path) as connection:
        limited = AnalystTools(Warehouse(connection, db_path, QueryLimits(seconds=0.001)))
        assert "error" in limited.run_sql("SELECT sum(sin(i)) FROM range(10000000) t(i)")
        assert AnalystTools(Warehouse(connection, db_path)).run_sql("SELECT 1")["rows"] == [[1]]


def test_indicator_must_be_an_existing_column(db_path: Path) -> None:
    import duckdb

    from dataset.warehouse import InvalidQueryError

    with duckdb.connect(str(db_path)) as db:
        db.execute("INSERT INTO indicators SELECT ?, 'title', 'info', 'unit', 'sample'", ['a"b'])
        warehouse = Warehouse(db, db_path)
        with pytest.raises(InvalidQueryError):
            warehouse.country_series("World", 'a"b', 2020, 2021)
        db.execute('ALTER TABLE emissions ADD COLUMN "a""b" INTEGER DEFAULT 2')
        assert warehouse.country_series("World", 'a"b', 2020, 2021)[1] == [(2021, 2.0)]


def test_sql_worker_memory_limit_isolated_from_next_call(db_path: Path) -> None:
    with open_read_only(db_path) as connection:
        limited = AnalystTools(Warehouse(connection, db_path, QueryLimits(memory_bytes=1)))
        assert "error" in limited.run_sql("SELECT 1")
        assert AnalystTools(Warehouse(connection, db_path)).run_sql("SELECT 2")["rows"] == [[2]]


def test_worker_result_rejects_malformed_fields() -> None:
    from typing import Any

    from dataset.warehouse import QueryResult

    for columns, rows, truncated in [
        (1, [[1]], False),
        (["a"], [[1]], "false"),
        (["a"], [[1, 2]], False),
    ]:
        payload: Any = {"columns": columns, "rows": rows, "truncated": truncated}
        with pytest.raises(ValueError):
            QueryResult(**payload)


def test_worker_rejects_bad_requests_and_replies() -> None:
    from dataset.isolation import QueryRequest, WorkerError, decode_result

    with pytest.raises(ValueError):
        QueryRequest.model_validate_json(b'{"database":"db","sql":"SELECT 1","max_rows":true}')
    for payload in [b"private", b'{"columns":["x"],"rows":[[1]],"truncated":false}']:
        with pytest.raises(WorkerError) as error:
            decode_result(payload, 0)
        assert "private" not in str(error.value)
