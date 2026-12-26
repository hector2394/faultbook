# faultbook

Can you trust the judge that grades your AI agent? faultbook is a local web app for finding out. You import your agent's runs, label what went wrong, group the failures into named failure modes, then compare an automated check with your own labels before you rely on it. In a [blind test](docs/blind-tests.md), you can compare two frozen judges on the same unseen inputs and label each input once.

It runs on your computer and needs no account. It calls a model only if you add an OpenAI key and approve the cost of each run.

[Try the demo](https://hector2394.github.io/faultbook/) in your browser, with fictional data and nothing to install.

![A failed run in Review. The second lookup returned no rows, yet the agent still answered 42 MWh.](assets/review.png)

[Read the ADK case study](docs/case-study.md). A tool returned **112 Mt**, the agent answered **113 Mt**, and both checks passed. See which failures the checks caught in 24 scripted runs and reproduce the results locally.

## Architecture

![Trace files pass through the importer into a private local project, and the browser app reads evidence and saves labels there. Judges and blind tests can send approved requests to OpenAI.](assets/architecture.svg)

- **Importer** reads OpenTelemetry spans and logs or ordinary JSONL. The app checks files up to 125 MiB and shows the results before you confirm. In **Items**, search by source or by the preview of an input or producer ID. Press Enter on the first match to open it. If the connection drops, **Try again** reopens the same page or evidence version.
- **Split guard** keeps test and audit runs out of view, including reruns of the same question.
- **Local project** keeps a SQLite database and the original files in a folder only you can read.
- **Review** shows one run at a time and saves your verdict and note. On small screens, jump between the evidence and your decision. If loading fails, press Enter on **Try again**. [Group notes](docs/review.md#three-passes) keeps your selections as you search. **Inspect trace** moves focus to the execution. **Review evidence** shows save errors next to the decision or asks you to reload if the outcome is uncertain.
- **Judges** test development runs for required text, answer length or tool errors, or ask an OpenAI model. Approval waits for the current budget and any edits you need to save. See [what the live check covered](docs/paid-judge.md#limits). Results stay hidden until you have labeled every run of the same question.
- **Blind tests** compare a frozen judge with your labels on unseen inputs. Each saved label opens the next input. The last one opens the error report. If a confirmation goes missing, **Retry loading blind tests** checks what was saved and keeps your plan on the page if the test never started.

While a judge runs, you can switch browser tabs. The local server keeps saving results. Progress refreshes when you return. If the connection drops, retrying a progress check never starts a second run.

## Run locally

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

```sh
uv tool install https://github.com/hector2394/faultbook/releases/download/v1.0.0/faultbook-1.0.0-py3-none-any.whl
curl -LO https://raw.githubusercontent.com/hector2394/faultbook/v1.0.0/examples/quickstart/spans.jsonl
faultbook ui --project demo
```

Open the private link printed in the terminal, then find out which of two fictional runs made up its answer:

1. Choose **Import**, select `spans.jsonl` and name the source `demo`. Choose **Check file format**, then **Confirm import**.
2. Open **Review**. Both runs start with a failed lookup and end with the same answer, 42 MWh.
3. Press E to expand the calls or open the second `query_readings` call in each run. One returned the reading. The other returned no rows.
4. Pass the run with a reading. Fail the other one with a note about the missing evidence.
5. Import the file again. The receipt shows two unchanged runs and no new ones.

Both runs say **42 MWh**. Only one retrieved the reading. [Follow the evidence](docs/walkthrough.md) or [watch the 30-second video](assets/review.mp4).

![Fictional example. The judge passes both answers. The reviewer fails the run whose retry returned no rows. Four unusable verdicts leave the separate test inconclusive.](assets/review.gif)

The guides cover [importing your own runs](docs/import.md), [reviewing them](docs/review.md), [running local checks](docs/judges.md), [using a paid model as the judge](docs/paid-judge.md), [testing a judge blind](docs/blind-tests.md), [importing from Python](docs/python-import.md) and [the statistics](docs/statistics.md).

## Configuration

| Name | Required | What it does |
|---|---|---|
| `--project` | No | Opens or creates a project by name. The default is `default`. |
| `--home` | No | Stores projects in another private folder. |
| `FAULTBOOK_HOME` | No | Same as `--home`, and also used by Python imports. The default is `~/faultbook`. |
| `OPENAI_API_KEY` | No | Lets a judge ask an OpenAI model. faultbook reads it at startup and never saves it. |
| `--port` | No | Uses another local port when the default is busy. |
| `--read-only` | No | Shows a fictional run and judge report, and never opens your projects. |

## Structure

```text
src/faultbook/       # Python package
  ingest/            # readers, replay detection, splits and storage
  review/            # labels and failure modes
  judges/            # local checks, paid model judges and blind tests
  stats/             # error rates and intervals
  api/               # local web service
frontend/            # React app and a static demo with fictional data
experiments/         # simulation behind the statistics
examples/            # quickstart data and an agent that produces traces
docs/                # guides
```

## Tests

```sh
uv sync --locked
uv run --offline --locked python -m scripts.check_tests
```

See [Development](docs/development.md) for the frontend, package and agent checks.
