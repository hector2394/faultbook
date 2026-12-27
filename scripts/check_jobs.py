import json
import os
from typing import TypeGuard

SUITE_OUTPUTS = {
    "python312": ("tests",),
    "python315": ("tests",),
    "adk": ("tests",),
    "frontend": ("tests",),
    "browser": ("static_tests", "local_tests"),
    "package": (),
    "windows": (),
}


def _is_object(value: object) -> TypeGuard[dict[object, object]]:
    return isinstance(value, dict)


def check_jobs(jobs: object, attempt: str) -> None:
    if attempt != "1":
        raise ValueError("A workflow retry is diagnostic only")
    if not _is_object(jobs):
        raise ValueError("Expected an object with required jobs")
    for name in SUITE_OUTPUTS:
        if name not in jobs:
            raise ValueError(f"Missing required job: {name}")
    if len(jobs) != len(SUITE_OUTPUTS):
        raise ValueError("Expected only the required jobs")
    counts: dict[tuple[str, str], int] = {}
    for name, result_keys in SUITE_OUTPUTS.items():
        job = jobs[name]
        if not _is_object(job) or job.get("result") != "success":
            raise ValueError(f"{name} did not succeed")
        outputs = job.get("outputs")
        if not _is_object(outputs):
            raise ValueError(f"{name} has malformed outputs")
        if name in {"package", "windows"} and outputs.get("installed") != "both":
            raise ValueError(f"Missing {name} install checks")
        if name == "frontend" and outputs.get("build") != "production":
            raise ValueError("Missing frontend production build")
        for key in result_keys:
            count = outputs.get(key, "")
            if not isinstance(count, str) or not count.isdecimal() or int(count) <= 0:
                raise ValueError(f"{name} has no {key} results")
            counts[name, key] = int(count)
    if counts["python312", "tests"] != counts["python315", "tests"]:
        raise ValueError("Python suites differ in size")


if __name__ == "__main__":
    check_jobs(json.loads(os.environ["JOBS"]), os.environ["GITHUB_RUN_ATTEMPT"])
