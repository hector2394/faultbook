# Import from Python

Use this interface when your own code feeds a faultbook project. For the app, see [Import runs](import.md).

## Local imports

Pass a batch, a regular file and a reader to [`Project.import_file`](../src/faultbook/ingest/project.py). The reader gets a read-only snapshot and yields [records](../src/faultbook/ingest/records.py) one fragment at a time. The [synthetic example](../scripts/stress_ingest.py) splits each execution across two fragments.

Faultbook uses Pydantic to validate batch metadata before checking for replays. Reader constructors and mapping fingerprints stay the same.

Select the original file directly. Faultbook rejects a symbolic link at the filename and checks the parent directories before opening the file. If you have an expected SHA-256 digest, supply it as `Batch.file_fingerprint` to verify the bytes before parsing.

Use one-based line numbers. Give each fragment on the same line a distinct JSON Pointer. Escape `~` as `~0` and `/` as `~1` inside a path segment. Use string keys in JSON objects, integers for nanosecond timestamps and booleans for truncation flags. A malformed record rejects the whole batch.

The JSONL adapter always treats each line as an independent document, including when you remap fields or approve sharing. For other adapters, set `Batch(..., line_delimited=True)` when each line contains an independent document. If both imports declare this, faultbook compares remapped paths within each line. Otherwise it checks for related paths across the file to protect multiline evidence. Changing this setting triggers a fresh comparison. Earlier imports keep their existing reservations.

## Read a CSV export

For a file with columns `run`, `question` and `answer`, read the snapshot and yield one record per execution. This example treats an empty answer as missing. Use a new adapter version if you change what the columns mean.

```python
import csv
from pathlib import Path

from faultbook.ingest.project import Project
from faultbook.ingest.records import Batch, Location, Outcome, Record


def readings(path):
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        for row in rows:
            answer = row["answer"]
            yield Record(
                location=Location(rows.line_num),
                execution_id=row["run"],
                input=row["question"],
                outcome=Outcome("response", answer) if answer else Outcome("missing"),
            )


project = Project("readings")
project.import_file(Batch("meters", "meter-csv-v1"), Path("readings.csv"), readings)
```

Open the same project in the app. The reader runs in your Python process. Only map fields the judge may read to `input` and `outcome`. Keep reference answers in `reference`.

## Replays and reservations

Use the same source name across exports. Renaming a file has no effect. If a replay changes the origin, versions, selection or split, faultbook records that history and keeps the original batch. Changing the adapter or mapping makes faultbook compare the evidence again. Matching execution IDs within a source let later files fill gaps. Conflicting values keep their own file links.

An error can arrive before its detail. A later matching error with a detail enriches the execution or step. Receiving the shorter version last leaves the result unchanged. Explicit nulls count as supplied details. Different supplied details or truncation flags remain conflicts. Opening a project upgrades the SQLite views automatically and keeps the original observations and their file links.

Each new fact advances the evidence revision, even when it leaves the import result unchanged. To resolve a conflicting development field, pass one of the returned facts to `project.resolve(item.id, item.revision, fact, reason)`. Read the item again for the selected facts and reasons in `item.resolutions`. All original observations remain in `item.facts`. A different effective value for the chosen field reopens that conflict. Unrelated metadata leaves the decision in force. See `item.resolution_history` for current and superseded choices. Restricted items and stale revisions cannot be resolved this way. Once the selected input values agree across the group, the input conflict clears. Earlier values still protect the group from accidental exposure.

When separate runs disagree about the content of one stable input ID, first resolve any conflicting fields within each run. Read every development item in the group. Pass the tuple of items, one of their input facts and a reason to `project.resolve_input(items, fact, reason)`. The runs stay separate and keep their original facts and reservations. Check `item.input_history` for current and earlier choices. If a run’s field or match decisions change before you submit the group choice, read the group again. New input evidence reopens review. Unrelated metadata leaves the choice intact.

If a reader fails or you interrupt an import, retry the whole file. Faultbook validates the batch and syncs the raw file before SQLite commits. It saves the file with a write-through move on Windows and syncs the directory on macOS and Linux. If the last step fails, the next attempt checks and reuses the saved copy. After an interrupted delegated upload, either the owner or the adapter can retry the same file.

A rerun gets its own evidence and shares its input group's reservation. Without an input ID, faultbook compares the full input, including context. Without an execution ID, it stores each row separately.

If two anonymous rows in the first file have identical input but different input IDs, both count as `new` and `unresolved`. A possible match from another file or an earlier mapping stays out of `new` pending confirmation. Moving the same row to another JSON Pointer keeps both observations for review. A newly included independent line can still count as new. Adding or replacing an execution ID on a possible remap of the same source bytes also needs confirmation. When only one of two matching exports has an execution ID, the second observation waits for confirmation in either order. Distinct known runs and executions from separate sources stay independent.

For a possible match, read both development items and call `project.confirm_match(first, second, "replay", reason)` or use `"separate"`. The two items keep their original facts and file links. Read them again for `item.matches` and `item.match_history`. A new observation beyond metadata can require reassessment. The call rejects stale items, contradictory decisions and reserved material. Two independent rows in the same export stay separate even if you link both to another file. Migration 009 checks existing replay chains again. Each new import checks the affected groups and withdraws a chain if a remap shows independent rows, even when the facts are unchanged. You can inspect the original choices in `item.match_history` and review the cross-file matches again.

Use `project.development_ids()` for the individual observations. Use `project.execution_groups()` for groups of confirmed replays and separate runs. Pending identity matches stay out of those groups. Check provisional status, retirement and unresolved conflicts separately before validation.

Use `project.exposures(item.id)` to check the revision and decisions associated with each development read. SQLite migration 007 retains the original revision for older reads. When a selection event proves a later observation was already present, the recovered revision includes it. Check `legacy` and `uncertain` before using that history. Older reads lack decision snapshots. The local item and review views mark their records `uncertain` because those views show only part of the decision history. Opening a historical version records the evidence revision at that import. Reimporting unchanged observations keeps the same revision. A full `project.read()` records the active decisions.

When known executions have different input IDs but share one complete input, each execution counts separately. Anonymous executions, conflicting IDs on a single execution and incomplete inputs still need review.

The importer checks input messages on records and steps against reservations, even when only a log contains the prompt. For later model calls, it also compares the complete opening request before the first model reply or tool result. The request keeps its original system context. A match shares the stricter restriction and keeps each run’s evidence separate. Opening an older project applies the same check to saved evidence before the first read.

## Import visibility

Use `project.import_file(batch, path, read)` for owner imports, including enrichment, remapping and retries. Only the owner should see the summary.

For delegated uploads, the trusted adapter chooses the source name, reader and file path. Give each submitter a separate source name. Call `project.submit_file(batch, path, read)` and acknowledge receipt only. The method returns `None` for both accepted and rejected imports. The private `submissions` table records the outcome. Keep database access, diagnostics and timing private.

A delegated submission can contain up to 125 MiB of source data, 10,000 fragments and 100,000 facts. The staged records and the encoded fact keys and values each have a 256 MiB budget. Faultbook stages the file privately before taking the database writer lock. The adapter must also limit concurrent uploads and reader runtime. These submission limits leave owner imports unchanged.

A submission can assemble a new execution from several fragments in the same file. If any row matches an existing execution or input group, or the file bytes were imported before, faultbook rejects the entire submission. The owner can review the file and import it directly. This local interface assumes a trusted process.

The summary reports new, unchanged, enriched, conflicting and unresolved counts for development items only. These counts can overlap. For example, a new run without an input ID still needs review. Reserved items contribute only to the restricted count. The replay flag describes the file and mapping.

Migration 011 rechecks existing reservations before the first read. A plain system message and its single text part share a reservation across JSONL and OTLP. Original evidence and execution IDs stay separate.

Ordinary reads show development items only. Reading one records exposure. Possible matches inherit the strictest split, with audit taking precedence over test. If a changed fragment has no clear match, the restriction can cover the whole line or file, including unrelated items. Their evidence stays separate. Faultbook never reuses a merged group ID. A later link to an exposed development input retires the reserved group from independent use. Each group records an inherited retirement in its history.

## Read OTLP files offline

The internal [OTLP reader](../src/faultbook/ingest/otlp/reader.py) reads span and log exports without ADK. Group fragments by source and trace across both files before [summarizing a trace](../src/faultbook/ingest/otlp/summary.py). Matching span IDs link logs to calls. The summary counts each call once and flags disagreements.

If both a span header and a custom attribute named `status` disagree, the summary lists their values under `status` and `attributes.status`. The same rule applies to other headers and tool outcomes. The summary repeats the `attributes.` prefix until the key is unused.

The adapter keeps original messages, tool arguments, results and metadata for local storage. For new imports, the adapter treats separate `gen_ai.system_instructions` as leading system messages when matching reserved requests. A plain system string and a single text part with the same content match. Extra context stays distinct. The original export remains intact. Exports can contain personal data or secrets. Check the contents before importing or sharing them.

The reader checks [envelope size](../src/faultbook/ingest/otlp/stream.py#L9) and [record count](../src/faultbook/ingest/otlp/reader.py#L20) before emitting a record. Every span and log counts, including empty entries. It also limits [repeated metadata](../src/faultbook/ingest/otlp/reader.py#L19) across scopes. Split large batches into smaller envelopes if a limit is exceeded. [Trace limits](../src/faultbook/ingest/otlp/summary.py#L31-L32) apply across files when building a summary.

Run `uv run --offline --locked pytest tests/ingest/otlp` to try the synthetic examples.
