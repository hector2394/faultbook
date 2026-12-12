import json
import os
from typing import TypeGuard

SUITES = ("python312", "python315", "adk")


def _is_object(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)


def check_jobs(jobs: object, attempt: str) -> None:
    if attempt != "1":
        raise ValueError("A workflow retry is diagnostic only")
    if not _is_object(jobs) or set(jobs) != {*SUITES, "package"}:
        raise ValueError("Expected both Python versions, ADK and the package job")
    counts: dict[str, int] = {}
    for name in (*SUITES, "package"):
        job = jobs[name]
        if not _is_object(job) or job.get("result") != "success":
            raise ValueError(f"{name} did not succeed")
        outputs = job.get("outputs")
        if not _is_object(outputs):
            raise ValueError(f"{name} has malformed outputs")
        if name == "package":
            if outputs.get("installed") != "both":
                raise ValueError("Missing package install checks")
        else:
            count = outputs.get("tests", "")
            if not isinstance(count, str) or not count.isdecimal() or int(count) <= 0:
                raise ValueError(f"{name} has no test results")
            counts[name] = int(count)
    if counts["python312"] != counts["python315"]:
        raise ValueError("Python suites differ in size")


if __name__ == "__main__":
    check_jobs(json.loads(os.environ["JOBS"]), os.environ["GITHUB_RUN_ATTEMPT"])
