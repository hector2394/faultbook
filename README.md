# faultbook

Can you trust the judge that grades your AI agent? faultbook is a local web app for finding out. You import your agent's runs, label what went wrong, group the failures into named failure modes, then compare an automated check with your own labels before you rely on it. In a [blind test](docs/blind-tests.md), you can compare two frozen judges on the same unseen inputs and label each input once. Check the minimum sample size before starting, then see which errors they share and how many cases each skipped.

It runs on your computer and needs no account. Use offline checks, run a judge on your own machine or connect a [model service](docs/model-services.md). You approve the destination, evidence and cost before faultbook sends a request. You can also [rerun selected inputs](docs/local-run.md) with a trusted program of your own.

[Try two runs yourself](https://hector2394.github.io/faultbook/#/review/evidence/try-001). Both runs end with **67 MWh**. Check the evidence, label each run and choose **Reveal judge**. The exercise uses fictional data and needs no installation. For a worked example, [follow the 42 MWh walkthrough](docs/walkthrough.md).

![A failed run in Review. The second lookup returned no rows, yet the agent still answered 42 MWh.](assets/review.png)

[Read the ADK case study](docs/case-study.md). A tool returned **112 Mt**, the agent answered **113 Mt**, and both original checks passed. See how the [measurement check](docs/judges.md#measurement-matches-the-tool-result) caught that mismatch and handled six empty lookups for a misspelled country in the same 24 scripted runs.

## Architecture

![Files and results from a confirmed local command enter the private project through the importer. The browser reads evidence and saves labels there. Judges and blind tests can send approved requests to a local or remote service.](assets/architecture.svg)

- **Local command** runs a program you choose on selected development inputs after you confirm in the terminal. The program can access files and paid services.
- **Importer** reads OpenTelemetry spans and logs or ordinary JSONL. The app checks files up to 125 MiB and flags [duplicate JSONL rows](docs/import.md#duplicate-jsonl-rows) before you confirm. In **Items**, search by source or by the preview of an input or producer ID. Press Enter on the first match to open it. If the connection drops, **Try again** reopens the same page or evidence version.
- **Split guard** keeps test and audit runs out of view, including reruns of the same question.
- **Local project** keeps a SQLite database and the original files in a folder only you can read.
- **Compare** matches saved runs by input ID and shows where the recorded evidence first changed. Every input in the totals stays out of future blind tests.
- **Review** shows the question and final answer above the tool calls. You can label the answer and a failed attempt separately. On small screens, jump between the evidence and your decision. If loading fails, press Enter on **Try again**. [Group notes](docs/review.md#three-passes) keeps your selections as you search. **Inspect trace** moves focus to the execution. **Review evidence** shows save errors next to the decision or asks you to reload if the outcome is uncertain.
- **[Images](docs/images.md)** lets you count objects against a prompt or compare a detector's saved boxes with your own decisions. Try the boat example to see why a skipped image stays out of the miss rate.
- **Regression pairs** check a fix against a failure and a passing example. Every rule change needs a reason and fresh decisions. Reasons stay in the local project.
- **Verdicts** compares [imported grades](docs/external-verdicts.md) with your completed reviews. It counts only grades for the input and outcome you reviewed, separates grader versions and rejects malformed Unicode in version names.
- **Judges** check required text, answer length, [tool errors](docs/judges.md#recorded-tool-errors), [measurements and units](docs/judges.md#measurement-matches-the-tool-result), [numbers that match no tool result](docs/judges.md#numbers-match-the-tool-results) or [runs that end without a reply](docs/judges.md#run-ends-with-a-reply). You can also [ask a model](docs/paid-judge.md) or use your own scoring software. Approval waits for the current budget and any edits you need to save. See [what the live check covered](docs/paid-judge.md#limits). Results stay hidden until you have labeled every run of the same question.
- **Blind tests** compare a frozen judge with your labels on unseen inputs. Each saved label opens the next input. The last one opens the error report. If a confirmation goes missing, **Retry loading blind tests** checks what was saved and keeps your plan on the page if the test never started.

While a judge runs, you can switch browser tabs. The local server keeps saving results. Progress refreshes when you return. If the connection drops, retrying a progress check never starts a second run.

## Run locally

You need Python 3.12 or newer and [uv](https://docs.astral.sh/uv/).

The commands below install [faultbook 1.1.0](https://github.com/hector2394/faultbook/releases/tag/v1.1.0) and download two fictional runs. You can also [run from a checkout](docs/development.md#run-the-app-from-a-checkout). Use a new project for the [boat example](docs/images.md).

Use the checkout for the new Review layout, duplicate warnings and measurement check. The 1.1.0 release predates these changes. To use error ranges in an existing project, save and freeze a new tool-error revision.

On Windows, keep the [workspace](docs/import.md#private-workspace) in a private folder on a local drive. Version 1.0.0 cannot open Windows projects.

Before upgrading, stop faultbook and back up the entire workspace, including `budget.sqlite3` if present. Opening a project in 1.1.0 upgrades its database to version 30. To return to 1.0.0, restore the backup in a separate private folder and point `--home` there. The backup excludes later work and spending.

If you already installed faultbook with uv, add `--force` after `install` to replace it. After upgrading, [freeze a new revision](docs/judges.md#from-draft-to-result) for judges that read inputs, answers or tool results. Previous reports stay available.

```sh
uv tool install https://github.com/hector2394/faultbook/releases/download/v1.1.0/faultbook-1.1.0-py3-none-any.whl
curl -fLO https://raw.githubusercontent.com/hector2394/faultbook/v1.1.0/examples/quickstart/spans.jsonl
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

The guides cover [importing your own runs](docs/import.md), [comparing saved batches](docs/compare.md), [reviewing them](docs/review.md), [saving regression pairs](docs/review.md#regression-pairs), [checking an existing judge export](docs/external-verdicts.md), [running local checks](docs/judges.md), [using a model as the judge](docs/paid-judge.md), [testing a judge blind](docs/blind-tests.md), [importing from Python](docs/python-import.md) and [the statistics](docs/statistics.md).

## Configuration

**Help & activity** offers [optional counts](frontend/README.md#optional-activity-counts) for a walkthrough. Counting starts off. Totals stay in the browser until you erase them or clear site data.

If you get stuck, [report a confusing step](https://github.com/hector2394/faultbook/issues/new?template=review.yml). Include your version, the task, what you expected, what happened and a short fictional example. Issues are public. Keep private traces, local links, credentials and security reports out of them.

| Name | Required | What it does |
|---|---|---|
| `--project` | No | Opens or creates a project by name. The default is `default`. |
| `--home` | No | Stores projects in another private folder. |
| `FAULTBOOK_HOME` | No | Same as `--home`, and also used by Python imports. The default is `~/faultbook`. |
| `OPENAI_API_KEY` | No | Enables the built-in OpenAI judges. |
| `FAULTBOOK_MODELS` | No | Path to a local [TOML file](docs/model-services.md) with additional services, models and rates. Restart after editing it. |
| `--port` | No | Uses another local port when the default is busy. |
| `--read-only` | No | Shows a fictional run and judge report, and never opens your projects. |
| `run --item` or `run --pair` | Only for `run` | Selects development items or a saved regression pair. Follow with `--` and an absolute executable path. |

## Structure

```text
src/faultbook/       # Python package
  ingest/            # readers, replay detection, splits and storage
  comparison/        # saved executions matched by input ID
  regressions/       # versioned rules and hand-checked pairs
  runner/            # confirmed terminal commands on selected inputs
  review/            # labels and failure modes
  images/            # original images, COCO boxes and missed-object checks
  judges/            # offline checks, model services and blind tests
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
