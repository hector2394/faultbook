"""Generate fictional trace evidence without a provider."""

import asyncio
import json
from itertools import product
from pathlib import Path

import pytest
from main import BatchRequest, run_batch
from tests.scripted_llm import ScriptedLlm, text_reply, tool_call
from tests.test_main import INSTRUCTION, QUESTION

from tests import sample_data

root = Path.cwd()
if not (root / "questions" / "main.jsonl").exists() or (root / "runs").exists():
    raise RuntimeError("Run the study from the faultbook checkout with the documented command.")
rows, turns, questions = [], [], []
for i, (state, retry, _repeat) in enumerate(
    product(("supported", "empty", "wrong", "unitless"), (False, True), range(3))
):
    year, value = 2000 + i, 100 + i
    rows.append(("Exampleland", year, "XXX", float(value), 1.0))
    questions.append(
        dict(
            QUESTION,
            id=f"sample{i}",
            dimensions=dict(QUESTION["dimensions"], entity="country"),
            question=f"How much CO2 did Exampleland emit in {year}? Give the number and unit.",
        )
    )
    if retry:
        turns.append(tool_call("run_sql", query="SELEC co2 FROM emissions"))
    turns.append(
        tool_call(
            "get_country_series",
            country="Examplland" if state == "empty" else "Exampleland",
            indicator="co2",
            start_year=year,
            end_year=year,
        )
    )
    turns.append(
        text_reply(str(value + int(state == "wrong")) + ("" if state == "unitless" else " Mt"))
    )

with pytest.MonkeyPatch.context() as pins:
    pins.setattr(sample_data, "EMISSIONS", rows)
    db = sample_data.make_database(root, pins)
questions_path = root / "batch.jsonl"
questions_path.write_text("".join(json.dumps(q) + "\n" for q in questions))
request = BatchRequest(
    questions_path=questions_path,
    limit=None,
    concurrency=1,
    db_path=db,
    instruction=INSTRUCTION,
    runs_dir=root / "runs",
    input_origin="synthetic",
)
model = ScriptedLlm(model="scripted", turns=turns)
manifest = asyncio.run(run_batch(model, request))
assert model.call_count == len(turns)
(root / "location").write_text(manifest.run_id)
