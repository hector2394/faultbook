import json
import os
from collections.abc import Mapping
from typing import cast

SUITES = ("python312", "python315", "adk")


def check_jobs(jobs: Mapping[str, Mapping[str, object]], attempt: str) -> None:
    if attempt != "1":
        raise ValueError("A workflow retry is diagnostic only")
    if set(jobs) != {*SUITES, "package"}:
        raise ValueError("Expected both Python versions, ADK and the package job")
    counts: dict[str, int] = {}
    for name, job in jobs.items():
        if job.get("result") != "success":
            raise ValueError(f"{name} did not succeed")
        outputs = cast(dict[str, str], job.get("outputs", {}))
        if name == "package":
            if outputs.get("installed") != "both":
                raise ValueError("Missing package install checks")
        else:
            count = outputs.get("tests", "")
            if not count.isdecimal() or int(count) <= 0:
                raise ValueError(f"{name} has no test results")
            counts[name] = int(count)
    if counts["python312"] != counts["python315"]:
        raise ValueError("Python suites differ in size")


if __name__ == "__main__":
    check_jobs(json.loads(os.environ["JOBS"]), os.environ["GITHUB_RUN_ATTEMPT"])
