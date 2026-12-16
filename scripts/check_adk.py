"""Run the case study on disposable synthetic inputs."""

import json
import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT / "src/faultbook/_workspace.py"


def prepare_copy(source: Path, destination: Path, *, verify_public: bool = False) -> None:
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copyfile(source / name, destination / name)
    prompts_dir = source / "prompts"
    if prompts_dir.is_symlink():
        raise ValueError("Unexpected prompt link")
    prompt = prompts_dir / "instruction.md"
    if prompt.is_symlink():
        raise ValueError("Unexpected prompt link")
    if prompt.is_file():
        (destination / "prompts").mkdir()
        shutil.copyfile(prompt, destination / "prompts" / "instruction.md")
    for folder in ("src", "tests"):
        for path in (source / folder).rglob("*.py"):
            target = destination / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            if path.is_symlink():
                if path != source / "src/_workspace.py" or path.resolve(strict=True) != WORKSPACE:
                    raise ValueError("Unexpected Python source link")
                shutil.copyfile(WORKSPACE, target)
            else:
                shutil.copyfile(path, target)
    questions = destination / "questions"
    questions.mkdir()
    for name, count in (("main", 200), ("fresh", 100)):
        with (questions / f"{name}.jsonl").open("x", encoding="utf-8") as file:
            for index in range(count):
                print(_synthetic_question(f"{name}-{index}", index), file=file)
        if verify_public:
            published = source / "questions" / f"{name}.jsonl"
            expected = questions / published.name
            if (
                published.is_symlink()
                or not published.is_file()
                or published.read_bytes() != expected.read_bytes()
            ):
                raise ValueError(f"Missing or changed public fixture: {published.name}")


def _synthetic_question(key: str, index: int) -> str:
    dimensions = {
        "question_type": ("lookup", "comparison", "trend", "ranking"),
        "entity": ("country", "region", "aggregate", "misspelled", "nonexistent"),
        "time": ("single_year", "range", "out_of_range", "unspecified"),
        "wording": ("precise", "vague"),
    }
    return json.dumps(
        {
            "id": key,
            "question": f"Synthetic fixture {key}?",
            "dimensions": {
                name: values[index % len(values)] for name, values in dimensions.items()
            },
        }
    )


def main() -> None:
    with TemporaryDirectory() as directory:
        work = Path(directory)
        prepare_copy(
            ROOT / "examples/adk-case-study",
            work,
            verify_public=os.environ.get("GITHUB_ACTIONS") == "true",
        )
        subprocess.run(["uv", "sync", "--locked", "--python", "3.13"], cwd=work, check=True)
        for command in (
            ["ruff", "format", "--check", "."],
            ["ruff", "check", "."],
            ["pyright"],
            ["python", str(ROOT / "scripts/check_tests.py")],
        ):
            subprocess.run(["uv", "run", "--offline", "--locked", *command], cwd=work, check=True)


if __name__ == "__main__":
    main()
