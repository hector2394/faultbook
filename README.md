# faultbook

faultbook compares an automated judge with human labels for one failure mode at a time. This first Python package runs offline. The checks use synthetic inputs.

With a 20% miss limit, a judge that caught all 16 failures still has a 95% upper miss bound of 20.59%. Catching all 17 lowers the bound to 19.51%. Only the second result meets that limit. False alarms have a separate limit.

## Run the packaged app

Install a built wheel with Python 3.12 or newer. The package includes the frontend and needs no Node.js at runtime. To make a wheel from this checkout, follow the [build checks](#run-the-checks).

```sh
faultbook ui --project my-project
```

Open the private localhost link printed in the terminal. Use `--home` to choose another private workspace or `--port` if the default port is busy. An existing project is opened as-is. The app does not load sample data unless you import it.

To try an editable import, use [sample-v1.jsonl](src/faultbook/sample-v1.jsonl) in a separate project. Choose **Development**, map `/input` and `/result`, confirm the actual response, and optionally map `/run` to the execution ID. Save the import, then open its answer in **Items**.

```sh
faultbook ui --read-only
```

The read-only command serves one fictional execution from the package. It does not open private workspaces. Imports, decisions, exports and downloads are unavailable.

## Local imports

Pass a batch, a regular file and a reader to [`Project.import_file`](src/faultbook/ingest/project.py). The reader gets a read-only snapshot and yields [records](src/faultbook/ingest/records.py) one fragment at a time. The [synthetic example](scripts/stress_ingest.py) splits each execution across two fragments.

Faultbook uses Pydantic to validate batch metadata before checking for replays. Reader constructors and mapping fingerprints stay the same.

Select the original file directly. Faultbook rejects a symbolic link at the filename and checks the parent directories before opening the file. If you have an expected SHA-256 digest, supply it as `Batch.file_fingerprint` to verify the bytes before parsing.

Use one-based line numbers. Give each fragment on the same line a distinct JSON Pointer. Escape `~` as `~0` and `/` as `~1` inside a path segment. Use string keys in JSON objects, integers for nanosecond timestamps and booleans for truncation flags. A malformed record rejects the whole batch.

The JSONL adapter always treats each line as an independent document, including when you remap fields or approve sharing. For other adapters, set `Batch(..., line_delimited=True)` when each line contains an independent document. If both imports declare this, faultbook compares remapped paths within each line. Otherwise it checks for related paths across the file to protect multiline evidence. Changing this setting triggers a fresh comparison. Earlier imports keep their existing reservations.

### Run the local import preview

[Build the frontend](frontend/README.md#run-locally) from this checkout. From the repository root, start the local service:

```sh
uv run --locked python -m faultbook.api --home "$HOME/faultbook" --project jsonl-preview --frontend frontend/dist
```

Open the access link printed in your terminal. It unlocks the app for that tab until the service stops. After a restart, open the fresh link before returning to a saved item. If the project database is replaced while the service is running, restart the service for the intended project and open its new link. Choose the source and file. Faultbook recognizes OTLP span and log exports by their structure, even when both use `.jsonl`. Import related span and log files under the same source. Confirm the save to inspect their trace in Items.

For ordinary JSONL, map fields against a synthetic template with the same shape. Confirm which field holds the actual response. You can correct the mapping without uploading the file again. Validation reads the whole file before offering to save either format. Confirmed JSONL items show actual responses and references separately.

Map **Ordered evidence** to an array to inspect its entries in order. Under **Private metadata (optional)**, select any extra fields you want to keep locally. Choose paths that do not overlap other mapped fields. The saved mapping lists the paths. Metadata values stay out of evidence views.

After a successful development JSONL import with no restricted items, the app can remember the mapping for that source. It checks every row before offering the mapping again and asks you to confirm the actual response field. A change inside a mapped object or array may require a new mapping. If you import successfully with a mapping that cannot be reused, the receipt explains why and keeps any previous mapping. For a verified development upload, the receipt lists up to 20 validation errors with line numbers. For a nested error, it shows the closest path from your template or mapping. Reserved uploads show counts only. Faultbook checks the file and mapped input and execution identities before showing error details, including when you reopen a receipt. If a project has reservations and Faultbook cannot identify an invalid row, it shows counts only. A reservation can also withdraw a saved mapping. The open form checks again while it shows the offer. If the offer disappears, map the fields again using a synthetic template.

Import status survives service restart. A saved receipt confirms the whole batch. A draft interrupted by restart or expired before confirmation needs a fresh upload. If the result cannot be confirmed, check the receipt again before retrying. Reimporting the same bytes and mapping under the same source does not duplicate items.

The browser offers **Development**, **Challenge cases**, **Reserved test**, and **Reserved audit**. Challenge cases are hand-picked and stay in development. Reserved imports return counts only. Matching reruns stay reserved, even when a later import selects Development. A previously visible run becomes unavailable when reserved, but its exposure history is kept.

The browser has no Random option or provenance fields. Use the internal local API to record an owner-declared random draw with its population and procedure, or to supply an optional origin and producer versions. Faultbook does not verify representativeness. It rejects a Random declaration for a previously imported Challenge file under the same source, even if the file is renamed or remapped. Re-upload it as Challenge, or choose a separate draw. Keep the workspace private and leave the service on its loopback address.

In **Items**, search the input preview, source or producer ID. Choose **Conflict** or an outcome and press **Search** to narrow the list. Use J and K or the arrow keys to move through a page, then press Enter to open an execution. **Back to items** keeps the page and filters. Search covers only the text available in the list. Large or disputed inputs may have no preview.

Each page shows up to 25 development executions. Faultbook records exposure to the previews it returns, even if you never open the details.

Open **Evidence history** on a development execution to see supported observations from the contributing files and their recorded producer versions. Missing provenance stays unknown. For JSONL, each mapped evidence entry has its own path, such as `/steps/0`. Use **Review evidence** to choose between conflicting entries at the same path. Large versions can omit some entries. The original files stay private. Old links show the exact available observations or become unavailable when the item is reserved. Faultbook records exposure to development evidence shown in authorized comparisons.

Open **Review evidence** to choose an observed conflicting value, confirm a possible repeat or separate execution, or choose the input for a disputed stable ID. A reason is required. If the evidence or another review changes before you save, reopen the comparison. The original observations stay in history. Private metadata and oversized values stay out of the choices. You can still resolve an independent field when all its alternatives fit. Oversized comparisons stay read-only. A step’s status and outcome stay read-only because changing one alone can misstate the tool result. You can still resolve an independent conflict such as the step name. Source versions and supported step choices show the span they belong to.

To test the local import with a synthetic file and a temporary SQLite project, build the frontend and run the local Playwright configuration from `frontend/`:

```sh
npm run build
PLAYWRIGHT_BROWSERS_PATH=0 npm run test:browser:local
```

Run the command again for another clean project. This suite is separate from the offline demo checks.

### Review development executions

Open **Review** in the local workspace. The queue shuffles new inputs and keeps executions from the same input together within each addition. Test and audit items stay out of both passes.

1. In **Outcome**, choose Pass (P), Fail (F) or Defer (D). A failure needs a note about the first problem. Link a tool call when relevant. Use J and K to navigate and U to undo the last active label.
2. In **Group notes**, create a failure mode with a decision rule and contrasting examples. Select notes and add them to one or more modes. Export selected examples only if you can store their evidence and review history safely. These hand-picked examples cannot establish a failure rate.
3. In **Failure modes**, choose a rubric and mark the issue Present (P), Absent (F) or Unreviewed (D). A passing answer can still have a tool failure. Changing the rule or examples starts a new revision. Renaming a mode keeps its labels.

If evidence conflicts or Faultbook cannot check it for conflicts, you can defer the execution or leave a mode unreviewed. Choose **Review evidence** to inspect the available choices. Return to **Review** after resolving conflicts to record a verdict.

Decisions stay in the local project. The browser remembers queue positions and filters when local storage is available. If preferences cannot be loaded or saved, Review shows a warning and you can keep labeling. If another tab changes the review, reload before saving again. Opening a project upgrades its database to version 22. Keep a backup before upgrading if you need to reopen it with an older release.

### Run a local judge

Open **Review** and choose **Judges**. If the project has no failure modes, save one in **Group notes** first. For example, a meter reading might require the text `MWh`.

1. Choose a saved mode. Check its current rule and the pass and fail examples you approved when saving the rubric. Keep those examples separate from development traces.
2. Select **Required text in each field** and enter `MWh`. Keep **Actual answer** selected. For JSONL, check each source and path, then choose **Approve selected JSONL fields**. Changing the selection or mapping requires fresh approval. Choose a development trace and **Preview exact payload** to see the rule and selected evidence. Instructions can use each selected placeholder once, such as `{answer}`. Imported braces stay literal. Rendered instructions are for review only. Only the packaged check determines the verdict.
3. Give a reason and choose **Save draft**, then **Freeze revision**. Run the frozen check on all eligible development traces. Resolve conflicts in Items first.
4. Record an outcome and a decision for every mode on every run of the same input. Defer and Unreviewed keep predictions hidden. Choose **Reveal result** and follow the trace link to inspect the evidence.

The text checks accept plain strings. The character limit adds the lengths of all selected fields. The tool check counts recorded errors, including errors followed by a successful retry. Missing text or incomplete tool evidence produces **Missing evidence**. **Check error** means the check raised an exception. Both count toward **Unsuccessful checks** once revealed. Neither counts as a failed verdict. If loading stops or **Run status unknown** appears, choose **Retry loading judges** to refresh progress without starting another run.

Editing a frozen judge starts a new draft. Open **Revision history** to compare versions. A changed rubric or development batch requires a new freeze. Renaming a mode leaves the judge unchanged. The project keeps earlier results and the original decisions across reruns of an input. Review history marks labels recorded after the first reveal as informed by the judge. When inputs are linked, the earliest reveal across them applies. Restarting the server marks unfinished runs interrupted. Start a new run to try again.

The [packaged checks](src/faultbook/judges/checks.py) run offline. They accept no scripts or module paths. Protected JSONL paths, reference fields, review notes, human decisions and reserved traces stay outside the payload. These development results do not establish judge accuracy.

### Private workspace

Each project stores `faultbook.db` and the original bytes in `raw/` under `~/faultbook/<project>/`. Set `FAULTBOOK_HOME` or pass `home=` to choose another workspace. Keep it private. The database and raw files contain reserved inputs.

Use input and workspace directories owned by your account or the system. Faultbook rejects user-created links in these paths and shared writable parents unless the sticky bit protects their entries, as in a system temporary directory. Project directories and database files must be owner-only. Database links are rejected.

Keep extended access grants off these paths. Faultbook checks for macOS access control entries that grant permissions and for Linux access or default ACLs. If a folder is shared, choose a private location. Faultbook leaves existing permissions unchanged.

### Replays and reservations

Use the same source name across exports. Renaming a file has no effect. If a replay changes the origin, versions, selection or split, faultbook records that history and keeps the original batch. Changing the adapter or mapping makes faultbook compare the evidence again. Matching execution IDs within a source let later files fill gaps. Conflicting values keep their own file links.

An error can arrive before its detail. A later matching error with a detail enriches the execution or step. Receiving the shorter version last leaves the result unchanged. Explicit nulls count as supplied details. Different supplied details or truncation flags remain conflicts. Opening a project upgrades the SQLite views automatically and keeps the original observations and their file links.

Each new fact advances the evidence revision, even when it leaves the import result unchanged. To resolve a conflicting development field, pass one of the returned facts to `project.resolve(item.id, item.revision, fact, reason)`. Read the item again for the selected facts and reasons in `item.resolutions`. All original observations remain in `item.facts`. A different effective value for the chosen field reopens that conflict. Unrelated metadata leaves the decision in force. See `item.resolution_history` for current and superseded choices. Restricted items and stale revisions cannot be resolved this way. Once the selected input values agree across the group, the input conflict clears. Earlier values still protect the group from accidental exposure.

When separate runs disagree about the content of one stable input ID, first resolve any conflicting fields within each run. Read every development item in the group. Pass the tuple of items, one of their input facts and a reason to `project.resolve_input(items, fact, reason)`. The runs stay separate and keep their original facts and reservations. Check `item.input_history` for current and earlier choices. If a run’s field or match decisions change before you submit the group choice, read the group again. New input evidence reopens review. Unrelated metadata leaves the choice intact.

If a reader fails or you interrupt an import, retry the whole file. Faultbook validates the batch and syncs the raw file and its directory before SQLite commits. If the last step fails, the next attempt checks and reuses the saved copy. After an interrupted delegated upload, either the owner or the adapter can retry the same file.

A rerun gets its own evidence and shares its input group's reservation. Without an input ID, faultbook compares the full input, including context. Without an execution ID, it stores each row separately.

If two anonymous rows in the first file have identical input but different input IDs, both count as `new` and `unresolved`. A possible match from another file or an earlier mapping stays out of `new` pending confirmation. Moving the same row to another JSON Pointer keeps both observations for review. A newly included independent line can still count as new. Adding or replacing an execution ID on a possible remap of the same source bytes also needs confirmation. When only one of two matching exports has an execution ID, the second observation waits for confirmation in either order. Distinct known runs and executions from separate sources stay independent.

For a possible match, read both development items and call `project.confirm_match(first, second, "replay", reason)` or use `"separate"`. The two items keep their original facts and file links. Read them again for `item.matches` and `item.match_history`. A new observation beyond metadata can require reassessment. The call rejects stale items, contradictory decisions and reserved material. Two independent rows in the same export stay separate even if you link both to another file. Migration 009 checks existing replay chains again. Each new import checks the affected groups and withdraws a chain if a remap shows independent rows, even when the facts are unchanged. You can inspect the original choices in `item.match_history` and review the cross-file matches again.

Use `project.development_ids()` for the individual observations. Use `project.execution_groups()` for groups of confirmed replays and separate runs. Pending identity matches stay out of those groups. Check provisional status, retirement and unresolved conflicts separately before validation.

Use `project.exposures(item.id)` to check the revision and decisions associated with each development read. SQLite migration 007 retains the original revision for older reads. When a selection event proves a later observation was already present, the recovered revision includes it. Check `legacy` and `uncertain` before using that history. Older reads lack decision snapshots. The local item and review views mark their records `uncertain` because those views show only part of the decision history. Opening a historical version records the evidence revision at that import. Reimporting unchanged observations keeps the same revision. A full `project.read()` records the active decisions.

When known executions have different input IDs but share one complete input, each execution counts separately. Anonymous executions, conflicting IDs on a single execution and incomplete inputs still need review.

The importer checks input messages on records and steps against reservations, even when only a log contains the prompt. For later model calls, it also compares the complete opening request before the first model reply or tool result. The request keeps its original system context. A match shares the stricter restriction and keeps each run’s evidence separate. Opening an older project applies the same check to saved evidence before the first read.

### Import visibility

Use `project.import_file(batch, path, read)` for owner imports, including enrichment, remapping and retries. Only the owner should see the summary.

For delegated uploads, the trusted adapter chooses the source name, reader and file path. Give each submitter a separate source name. Call `project.submit_file(batch, path, read)` and acknowledge receipt only. The method returns `None` for both accepted and rejected imports. The private `submissions` table records the outcome. Keep database access, diagnostics and timing private.

A delegated submission can contain up to 125 MiB of source data, 10,000 fragments and 100,000 facts. The staged records and the encoded fact keys and values each have a 256 MiB budget. Faultbook stages the file privately before taking the database writer lock. The adapter must also limit concurrent uploads and reader runtime. These submission limits leave owner imports unchanged.

A submission can assemble a new execution from several fragments in the same file. If any row matches an existing execution or input group, or the file bytes were imported before, faultbook rejects the entire submission. The owner can review the file and import it directly. This local interface assumes a trusted process.

The summary reports new, unchanged, enriched, conflicting and unresolved counts for development items only. These counts can overlap. For example, a new run without an input ID still needs review. Reserved items contribute only to the restricted count. The replay flag describes the file and mapping.

Migration 011 rechecks existing reservations before the first read. A plain system message and its single text part share a reservation across JSONL and OTLP. Original evidence and execution IDs stay separate.

Ordinary reads show development items only. Reading one records exposure. Possible matches inherit the strictest split, with audit taking precedence over test. If a changed fragment has no clear match, the restriction can cover the whole line or file, including unrelated items. Their evidence stays separate. Faultbook never reuses a merged group ID. A later link to an exposed development input retires the reserved group from independent use. Each group records an inherited retirement in its history.

## Run the checks

Use Python 3.12 or newer, uv and Node for Pyright. The setup command selects Python 3.13 for the experiment. Run from the repository root. The first sync needs the locked packages in the uv cache or access to the package index.

```sh
uv sync --locked --python 3.13
uv run --offline --locked ruff format --check src tests experiments scripts
uv run --offline --locked ruff check src tests experiments scripts
PYRIGHT_PYTHON_IGNORE_WARNINGS=1 uv run --offline --locked pyright
uv run --offline --locked python -m scripts.check_tests
```

The test runner requires every collected case to pass once. For a single local test file, use `uv run --offline --locked pytest tests/stats/test_intervals.py`.

Run the [frontend checks](frontend/README.md#tests) first. Use the same `frontend/dist` produced by those checks to build the distributions:

```sh
uv run --offline --locked python -m scripts.check_package --out-dir dist/package
```

The build checks every archive member, including the frontend assets, migrations and licenses. It installs the direct wheel and the wheel rebuilt from the source archive in separate offline environments outside the checkout. Each installation launches both app modes, checks the responses and runs the ingest suite. The command keeps verified archives under `dist/package`. From a Python environment, install the wheel with `python -m pip install dist/package/dist/faultbook-*.whl`; on a disconnected machine, install the runtime dependencies from a local wheel cache first.

[CI](.github/workflows/ci.yml) runs Python 3.12 and 3.15, the separate ADK suite, and both package installs. The frontend job checks generated API types and builds the app once. Chromium runs the static demo and the local import workflow against that build, with only loopback available. See the [frontend test commands](frontend/README.md#tests) to run the checks locally.

The `required` job needs first-attempt results from every suite. Missing, skipped, empty or retried runs cannot clear the gate. Use `actionlint .github/workflows/ci.yml` to check workflow syntax locally. The Python suite checks coverage separately for a random sample and a fixed batch with ten failures.

### Read OTLP files offline

The internal [OTLP reader](src/faultbook/ingest/otlp/reader.py) reads span and log exports without ADK. Group fragments by source and trace across both files before [summarizing a trace](src/faultbook/ingest/otlp/summary.py). Matching span IDs link logs to calls. The summary counts each call once and flags disagreements.

If both a span header and a custom attribute named `status` disagree, the summary lists their values under `status` and `attributes.status`. The same rule applies to other headers and tool outcomes. The summary repeats the `attributes.` prefix until the key is unused.

The adapter keeps original messages, tool arguments, results and metadata for local storage. For new imports, the adapter treats separate `gen_ai.system_instructions` as leading system messages when matching reserved requests. A plain system string and a single text part with the same content match. Extra context stays distinct. The original export remains intact. Exports can contain personal data or secrets. Check the contents before importing or sharing them.

The reader checks [envelope size](src/faultbook/ingest/otlp/stream.py#L9) and [record count](src/faultbook/ingest/otlp/reader.py#L20) before emitting a record. Every span and log counts, including empty entries. It also limits [repeated metadata](src/faultbook/ingest/otlp/reader.py#L19) across scopes. Split large batches into smaller envelopes if a limit is exceeded. [Trace limits](src/faultbook/ingest/otlp/summary.py#L25-L26) apply across files when building a summary.

Run `uv run --offline --locked pytest tests/ingest/otlp` to try the synthetic examples.

### ADK example

The example uses its own environment. Its [workspace helper](examples/adk-case-study/src/_workspace.py) links to the same standard-library file as the importer. Keep that link intact when checking out the repository. The isolated test runner copies the helper into its temporary project and rejects unexpected Python source links.

Run `python3 scripts/check_adk.py` from the root. It copies only Python sources, tests and dependency files into a temporary directory, creates synthetic question sets, and syncs the example's own lockfile with Python 3.13. GitHub Actions also compares the shipped fixtures with those generated examples and fails if either file is missing or changed. Local checks leave existing question files untouched. The runner then runs Ruff, strict Pyright and pytest. With dependencies cached, run `UV_OFFLINE=1 PYRIGHT_PYTHON_IGNORE_WARNINGS=1 python3 scripts/check_adk.py` to keep setup offline too.

## Prepare an execution file

The [JSONL reader](src/faultbook/ingest/jsonl/reader.py) expects one UTF-8 object per line. Map the full input and confirm the actual response with JSON Pointers such as `/messages` and `/result/text`. Map reference answers separately. When mapping `/result/text`, a null `result` leaves the response and its sibling fields absent in both templates and imported rows. A row without a response needs an explicit execution error or a missing flag set to `true`. The combined UTF-8 size of the indexed evidence paths in one row cannot exceed 8 MiB. An unpaired surrogate counts as its six-byte JSON escape. If any line fails validation, correct the file or mapping and retry the whole import. Validation counts each oversized line once and continues so the report can include later errors. The import stops if reading fails or the reader cannot rewind after checking the format.

Use a synthetic template to pick fields. A development preview requires a verified file and clearance for the exact line. Reserved previews show only counts. Each judge or export field needs approval for that source and mapping. A shared path must distinguish object keys from array indexes at every step. Keep large numeric IDs as integers or strings. The reader rejects decimals that would lose precision in storage.

The reader recognizes OTLP before offering field selection, including a formatted first document and leading blank lines. A nonseekable stream can buffer up to 16 MiB or 65,536 lines for this check.

Each JSONL line can use up to 1 MiB including the line ending, 65,536 JSON values including the root, 64 levels below the root and 4,096 characters per escaped pointer. Exceeding a limit rejects the import. The picker shows up to 256 fields and 256 changed paths. A truncated preview still counts changes across the entire accepted row.

## Read the results

A failure is positive. Sensitivity is the share of human failures caught. Specificity is the share of human passes cleared. The [scoring code](src/faultbook/stats/scoring.py) counts misses over paired human failures and false alarms over paired human passes. It reports deferred and missing human labels separately from missing or failed judge calls. The raw flag rate uses all valid judge calls, including those without a human label.

Choose one execution per input before scoring. Repeated inputs are rejected. Only independent, complete calibration samples support error-limit decisions. A two-sided 95% exact interval meets a limit when its upper endpoint is at or below it. A lower endpoint strictly above the limit exceeds it. All other cases are inconclusive.

A random sample of human labels gets a 95% Wilson interval. A fully reviewed batch gets its observed fraction. Challenge cases and samples balanced by outcome cannot estimate prevalence directly. See the [binomial interval formulas](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm).

## Reproduce the experiment

```sh
uv run --offline --locked python -m experiments
```

Use CPython 3.13 to reproduce the simulation. The [experiment](experiments/simulation.py) uses seed 8821. The balanced study draws 40 human failures and 40 passes for calibration, then 100 independent target predictions. The baseline has 90% sensitivity, 95% specificity and 10% prevalence.

The reference uses [Figure 10 and equations 7 to 12](https://arxiv.org/html/2511.21140v4#S4.SS2). The paper says the unbiasedness result “relies on the invariance of the judge behavior between the test and calibration distributions”. The [independent check](tests/stats/test_adjustment.py) uses decimal arithmetic and expresses the calculation in terms of true and false positive rates.

Coverage is the share of returned intervals that contain the true failure rate. The reference column requires both classes, an observed J (sensitivity plus specificity minus one) of at least 0.05 and a positive adjusted denominator. The numerical checks also require the two exact lower endpoints to sum to more than one and the unrounded corrected fraction to lie in [0, 1].

| Balanced study, exact binomial weights | Reference withheld | Reference coverage | Withheld after checks | Coverage after checks |
| --- | ---: | ---: | ---: | ---: |
| Baseline | <0.01% | 97.02% | 4.01% | 98.49% |
| 1% prevalence | <0.01% | 98.20% | 37.41% | 98.46% |
| 55% sensitivity and specificity | 28.64% | 96.67% | 98.43% | 67.09% |
| Target specificity falls to 90% | <0.01% | 89.17% | 0.72% | 89.21% |

The weak judge passes the numerical checks mainly when calibration happens to look unusually good. In 250,000 simulated trials, the rule returned 3,952 intervals and 2,666 covered the true rate. With the specificity shift, the rule returned almost every interval and still fell short of 95% coverage.

**The correction stays provisional.** Sample size matters. With just three target predictions, the baseline checks return an interval in 43.35% of trials. Coverage among those intervals drops from 98.49% to 90.02%, below a 95% target.

Before validation, freeze the scenarios, thresholds and sample sizes. The balanced example uses `plan = StudyPlan(requirements, calibration_size=80, target_size=100, fixed_failures=40)`. That fixes the calibration sample at 40 human failures and 40 human passes. Omit `fixed_failures` for random calibration, where the class split can vary.

Record the plan that produced each result with `Evidence(..., plan=plan)` or `Evidence.simulated(..., plan=plan)`. Keep the original plan and pass it alongside the completed study to [`report(..., study=study, plan=plan)`](src/faultbook/stats/reporting.py). If any required evidence is missing, the plans differ or the samples do not match, the report keeps the raw rate and explains why it withheld the correction. Older calls without sample sizes or evidence plans also keep the raw rate.

The report also withholds corrections when validation is stale, inputs overlap, calibration labels or predictions are missing, or error rates cannot transfer. For simulations, specify the minimum returns and maximum standard error in advance. The current conservative rule uses the worst-case standard error and the lower endpoint of a 95% exact coverage interval. These examples establish no universal threshold. If the weak judge or the shift is plausible and the target is 95%, the report withholds every correction.

### Equal human effort

With 80 random human labels at 10% prevalence, the human-only interval averages 13.16 percentage points wide. The following reference results use the same label budget and 50,000 trials per scenario, restarting the seed each time. Draws proceed in order of human failures, caught failures, cleared passes and target flags. Mean widths use returned intervals only.

| Target predictions | Withheld | Coverage | Mean width in points |
| --- | ---: | ---: | ---: |
| 100, baseline | 0.056% | 94.47% | 22.30 |
| 1,000, baseline | 0.046% | 95.13% | 15.50 |
| 1,000, target specificity falls to 90% | 0.046% | 61.48% | 18.46 |
| 1,000, 97% sensitivity and 99% specificity on both samples | 0.020% | 98.95% | 10.28 |

### Why resampling only the labels falls short

Resampling just the calibration pairs holds the target flag rate fixed (Ch5, Python Code for Estimating Success Rates). In 25,000 balanced trials with 5,000 resamples per distinct calibration result, that interval covered 73.34% and averaged 11.24 points wide. The two-sample reference covered 97.02% and averaged 19.42 points wide. Fixing the batch at exactly ten failures changed bootstrap coverage to 81.55%.

Replaying those same trials with exact bootstrap cutoffs gives 73.60% and 81.69%. [Summing over all possible samples](experiments/bootstrap.py) gives 73.71% and 81.61%. The first difference comes from finite resampling, the second from which trials were drawn.

The simulation uses separate streams derived from the seed for resampling and the fixed batch. It prints standard errors for withholding, conditional coverage and width. Bootstrap standard errors condition on the cached resamples and omit variation from drawing a new cache.
