# ADK case study: emissions analyst

An agent built with Google's Agent Development Kit (ADK) that answers questions about CO₂ and greenhouse gas emissions, using four tools over a local DuckDB copy of Our World in Data's CO₂ dataset. The batch runner reads a file of questions and saves OpenTelemetry traces and ADK session files for each run.

Data: Global Carbon Budget (2026) – processed by Our World in Data, CC BY 4.0, from [owid/co2-data](https://github.com/owid/co2-data) at a pinned commit. The repository holds no data file. `prepare` downloads it, checks its sha256 and drops the five columns built on Energy Institute or EIA data.

## Architecture

![Architecture](assets/architecture.svg)

- **prepare**: downloads the pinned CSV and codebook, checks their sha256 and builds the DuckDB file.
- **DuckDB file**: the `emissions` and `indicators` tables, opened read-only with file and network access turned off.
- **Tools**: `search_indicators`, `describe_table`, `run_sql` and `get_country_series`, the agent's only access to the data.
- **ADK agent**: an `LlmAgent` with the instruction in `prompts/instruction.md`, capped at 12 model calls per question.
- **Batch runner**: runs each question in a fresh session, a few at a time, and records its trace id and status.
- **runs/<run-id>/**: OpenTelemetry spans and logs, the ADK session of each question, and the manifest. Keep the folder together. Faultbook does not yet include a reader for a complete ADK run.

## Example inputs

The two question files are synthetic fixtures for testing the file format and batch runner. They contain placeholder questions and no evaluation results. Running the live agent incurs model charges, including on placeholders. The offline tests below require no cloud credentials.

For a custom file, declare where the questions came from. Use `--input-origin synthetic` for invented questions or `--input-origin organic` for real ones. Only unchanged examples can omit the flag. The manifest, logs and spans record the same origin.

A live run sends questions to Vertex AI. Sessions and telemetry retain prompts and responses on disk. The runner creates owner-only run and session directories. Use only inputs approved for that service and keep the output private.

Tool errors give the model a short explanation without the underlying exception message. `run_sql` returns up to 50 rows. If the result would exceed 8 KiB of JSON, the tool asks for a smaller query.

## Run locally

Needs [uv](https://docs.astral.sh/uv/), the gcloud CLI and a Google Cloud project with Vertex AI enabled. Run from this directory in a checkout that preserves the [shared workspace helper](src/_workspace.py) link. The example uses its own lockfile.

```sh
gcloud auth application-default login
cp .env.example .env              # then set GOOGLE_CLOUD_PROJECT
uv sync
uv run src/main.py prepare        # download the dataset and build data/owid-co2.duckdb
uv run src/main.py run questions/main.jsonl --limit 3
uv run src/main.py run questions/main.jsonl
```

Use a `data/` directory you own where other accounts cannot write. Keep `runs/` private (mode `0700`) because manifests and sessions contain private input details. The runner refuses a shared folder and leaves its permissions unchanged. Parent directories must belong to you or the system. If others can write to a parent, it must protect its entries with the sticky bit, as a system temporary directory does.

Choose paths without extended access grants. The runner checks macOS permission grants and Linux access and default ACLs, including on parent directories. The CLI reports a rejected path without printing a traceback.

`prepare` checks the path before downloading, after each fetch and before rebuilding the database. It verifies each CSV and replaces any existing link at that filename without writing through it. Database builds recheck the pinned hashes and read only private snapshots of regular CSV files. The previous database stays in place until both tables have been built successfully. The new CSVs and database are readable and writable only by your account.

Before creating a run folder or calling the model, `run` rechecks the database path. The database must be a regular file you own. The runner rejects symbolic links, hard links and files writable by other accounts.

Use the database built by `prepare`. The runner checks that `main.emissions` and `main.indicators` are the only user tables and that there are no extra views. A database with unrelated tables, even in a different schema, fails before the model can query it.

The SQL tool runs each query and converts its results in a separate process. The worker validates each request. The batch checks column names, row widths, row counts and the truncation flag before returning results. The batch stops the worker after five seconds or when sampled resident memory exceeds 512 MiB. Memory can peak between samples. DuckDB uses a 256 MB memory setting and two threads. The worker rejects intermediate results over 256 KiB. The smaller 8 KiB limit applies to the reply sent to the model. The country series tool checks each indicator against the database columns and quotes the column name.

`run` prints the run ID and completion count and exits with 1 if any question failed. The manifest records the exception type or `ModelResponseError` for an error event such as a blocked reply. If saving the session also fails, the same error field lists both types in order, for example `RuntimeError, OSError`. The remaining questions still run.

The runner omits exception messages and tracebacks from question diagnostics and replaces tool argument validation details with a short error. Private session and trace files still contain the original prompts and tool arguments.

Run folders use a UTC timestamp and a fixed suffix (`YYYYMMDDTHHMMSSZ-run`). The input filename stays in the private manifest. The CLI omits the output path. If that name is taken, the runner tries `-2`, `-3` and so on. Two runs started in the same second each get their own folder and run ID. Earlier files stay untouched.

Question files, session writes and telemetry exports run outside the batch event loop. Settings reject blank model names and whitespace-only project or location values.

## Configuration

| Name | Required | What it does |
|---|---|---|
| `GOOGLE_CLOUD_PROJECT` | Yes, for `run` | Project billed for Vertex AI calls, read from the environment or `.env`. |
| `GOOGLE_CLOUD_LOCATION` | No | Vertex AI location. Defaults to `global`. |
| `CASE_STUDY_MODEL` | No | Model id. Defaults to `gemini-3.5-flash-lite`. |
| `--input-origin` | Custom files | `synthetic` or `organic`. |
| `--limit` | No | Runs the first N questions. Omit it to run all questions. Zero saves a manifest with no outcomes. Negative values are invalid. |
| `--concurrency` | No | Maximum questions running at once. Must be at least 1. Defaults to 4. |

## Structure

```
prompts/instruction.md        # the agent's instruction; its sha256 prefix is the prompt version
questions/main.jsonl          # 200 synthetic format examples
questions/fresh.jsonl         # 100 additional format examples
src/main.py                   # entry point: the prepare and run commands
src/config.py                 # settings read from the environment
src/dataset/                  # pinned download, database build, read-only queries
src/agent/                    # the four tools and the ADK agent
src/tracing/                  # OTLP JSON file export of spans and log records
src/batch/                    # question files, workflow, batch runner and manifest
tests/                        # offline tests with a scripted model
runs/<run-id>/                # output, gitignored:
  spans.otlp.jsonl            #   spans, GenAI semantic conventions 1.44, content included
  logs.otlp.jsonl             #   log records with prompts and responses
  sessions/<question-id>.json #   the ADK session of each question
  manifest.json               #   model, prompt version, ADK version, origin, and each question's trace id and status
```

Each question line holds an `id`, the `question` and its `dimensions`: question type (lookup, comparison, trend, ranking), entity (country, region, aggregate, misspelled, nonexistent), time (single year, range, out of range, unspecified) and wording (precise, vague).

Both `id` and `question` must contain at least one non-whitespace character. The runner preserves spacing and punctuation. IDs must be unique within the file, including after case folding and Unicode normalization. You can reuse them in later runs.

The runner saves each session as `<id>.json`. The full filename can use up to 255 UTF-8 bytes, including the five bytes for `.json`. IDs cannot be `.` or `..`, start with a drive prefix such as `C:`, or contain `/`, `\` or a null byte. The runner also rejects filenames reserved on Windows, such as `CON.json` or `sample:alt.json`. These restrictions apply only to IDs.

The runner checks the entire file before applying `--limit`, creating a folder or calling the model. A duplicate ID error gives both line numbers without printing the ID or question text.

Tools report failures with `{"error": ...}`. The model receives a short hint for argument errors and a generic message for unexpected failures. The run can continue. An empty result comes back as data with `row_count` or `count` 0. In synthetic exports a successful tool span has status `OK`, including a lookup with no rows. Failed calls keep status `ERROR`. The tool response format stays the same.

## Tests

Follow the [ADK test instructions](../../docs/development.md#adk-example). The runner uses a temporary copy with synthetic questions and leaves local inputs untouched.

## Troubleshooting

`GOOGLE_CLOUD_PROJECT is not set. Copy .env.example to .env and fill it in.`: `run` needs the project that pays for Vertex AI calls. Copy `.env.example` to `.env` and set it.
