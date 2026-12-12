import pytest

from scripts.stress_ingest import run


@pytest.mark.parametrize("count", [1, 2, 19, 20, 21, 22, 23])
def test_stress_check_accepts_partial_cycles(
    count: int, capsys: pytest.CaptureFixture[str]
) -> None:
    run(count)
    assert f"{count} executions," in capsys.readouterr().out
