import pytest

from scripts.check_jobs import check_jobs


def passed() -> dict[str, dict[str, object]]:
    return {
        "python312": {"result": "success", "outputs": {"tests": "8"}},
        "python315": {"result": "success", "outputs": {"tests": "8"}},
        "adk": {"result": "success", "outputs": {"tests": "5"}},
        "package": {"result": "success", "outputs": {"installed": "both"}},
    }


def test_gate_accepts_complete_first_run() -> None:
    check_jobs(passed(), "1")


@pytest.mark.parametrize("status", ["failure", "cancelled", "skipped"])
def test_gate_requires_each_job_to_pass(status: str) -> None:
    jobs = passed()
    jobs["adk"]["result"] = status
    with pytest.raises(ValueError, match="adk"):
        check_jobs(jobs, "1")


def test_missing_job_and_rerun_cannot_pass() -> None:
    jobs = passed()
    with pytest.raises(ValueError):
        check_jobs(jobs, "2")
    jobs.pop("python315")
    with pytest.raises(ValueError):
        check_jobs(jobs, "1")


@pytest.mark.parametrize("job", ["python312", "python315", "adk", "package"])
def test_job_status_alone_cannot_replace_results(job: str) -> None:
    jobs = passed()
    jobs[job]["outputs"] = {}
    with pytest.raises(ValueError, match=job):
        check_jobs(jobs, "1")


def test_versions_must_run_the_same_suite() -> None:
    jobs = passed()
    jobs["python315"]["outputs"] = {"tests": "7"}
    with pytest.raises(ValueError):
        check_jobs(jobs, "1")


@pytest.mark.parametrize("outputs", [None, [], {"tests": 7}, {"tests": ["1"]}])
def test_malformed_job_outputs_fail_with_job_name(outputs: object) -> None:
    jobs = passed()
    jobs["python312"]["outputs"] = outputs
    with pytest.raises(ValueError, match="python312"):
        check_jobs(jobs, "1")


def test_non_object_job_can_never_report_success() -> None:
    jobs: dict[str, object] = dict(passed())
    jobs["adk"] = ["success"]
    with pytest.raises(ValueError, match="adk"):
        check_jobs(jobs, "1")
    with pytest.raises(ValueError, match="Expected"):
        check_jobs(list(jobs), "1")
