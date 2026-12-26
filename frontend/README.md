# faultbook frontend

Why did the judge pass an answer with no supporting evidence? Open **Review trace** and inspect call 2. Choose **Compare other run** to see how two retries led to the same 42 MWh answer. **Overview** keeps the selected failure mode and links back to its **Judge report**.

All traces, verdicts and study figures are fictional. The app serves its own fonts and assets. It makes no model calls and needs no credentials.

The judge report shows observed counts for paired verdicts. A missing verdict means no response was recorded. Empty replies and invalid verdicts count as failures. If validation is incomplete, both error rates stay inconclusive and the plots omit confidence intervals. Complete examples show each interval against its own preset limit.

## Architecture

![Practice labels stay in Review. Development traces supply the report preview and transcript. Only aggregate counts and intervals feed the study figures.](assets/architecture.svg)

- **[Sample](src/fixtures/sample.ts)** supplies precomputed results. The 100 locked inputs, 400 rate-sample inputs, 100 human-only labels and 50 fresh observations describe separate samples. Only totals and intervals appear for those samples.
- **[Review](src/review/ReviewPage.tsx)** shows saved development decisions or an editable practice queue. Press `?` for shortcuts. Number keys switch modes outside Practice. In Practice they leave the current item selected. A failed answer needs a note. Defer leaves the run unresolved. Reveal the judge only after labeling every run for the same input.
- **[Practice history](src/review/labels.ts)** stays in the current tab until reload or **Reset practice**. Undo records a reversal. Editing after reveal marks a decision as informed. Practice never changes the reports.

## Optional activity counts

Open **Help & activity** to turn on a local tally for a walkthrough. Counting starts with the current page. Each reload adds a page load. Entering Practice adds a visit, moving between its traces keeps the same visit, and revealing a judge adds one reveal. An import counts when you confirm the simulation. The installed app keeps a separate tally of page loads and successful import confirmations for all projects at the current local address. Restoring a receipt after reload does not count again.

Only the totals go into browser storage. You can select them to share manually. The app never sends them. Choose **Turn off and erase counts** to remove them. A different browser or address has its own setting. Concurrent tabs and interrupted requests can miss events. These counts cannot establish how many people used the app.

## Try a simulated import

Open **Items** and choose **Import examples**. The tab holds the simulated executions, mappings and decisions until reload. No files are read, uploaded or saved. Validation, matching and conflict counts follow scripted examples. They do not measure importer performance.

1. Choose `spans.jsonl`, a source and a sampling role. Keep **Development** to browse the results. **Validate full file** skips mapping for OTLP spans and logs, including exports with a `.jsonl` extension. Choose **Simulate import**, then **View items**.
2. Search for `Delta`. Use `J` and `K` or the arrow keys to move and `Enter` to open a trace. Both runs answer 38 MWh. Open the second tool span in each run to see which retry found a row. **Locate span** returns to the tree. Arrows scroll a focused pane. Use `J` and `K` to move between traces from there. A tool error says nothing about a human verdict.
3. Import `logs.jsonl` from the same source. The summary shows one new execution, one unchanged, one enriched and one conflict. Filter by **Conflict** to compare both answers.
4. For ordinary JSONL, choose `meters.jsonl`. Keep the whole `/messages` array or select `/messages/1/content`. Confirm `/result/text` as the actual response. The reference at `/output` never fills a missing answer. These examples include failed and missing responses, so keep `/error` and `/missing` mapped.
5. Try `late-error.jsonl` to see a failure on line 403. Cancel or retry the corrected example. Only a confirmed successful import changes Items. Reserved roles show counts and error categories only.

### Review a second import

- **Changed fields.** Choose `extended.jsonl` with the same source. New nested fields show their types in the preview. Confirm you reviewed them. Their values stay private.
- **Corrected mapping.** Reimport `meters.jsonl` with **Input ID** set to `/input/id` and **Ordered evidence** unmapped. Filter Items by **Conflict**. Open the first execution to compare versions. **Inspect version 1** still opens the original call. **Previous values** shows what changed. Both input IDs are searchable.
- **Exact replay.** Restore `/input.id` and `/calls` on that file. The same source, example and field choices count as unchanged, even after another mapping. Replaying a previous mapping preserves the last saved one. Switch the role to **Challenge** and inspect **Batch · role** to see both sampling roles.
- **Unknown execution IDs.** Changing **Execution ID** on the same example keeps each row linked to its original execution. To try matching across files, import `meters.jsonl` and then `extended.jsonl` from the same source with **Execution ID** unmapped. The synthetic prompt suggests candidates. Choose a replay or a separate execution for each row. If separate runs later share an execution ID, the next file with that ID asks you to choose again. Reimporting the same file keeps your decision. Cancel to leave the existing list intact.
- **Reserved replay.** Under a reserved role, choose **Finish simulation**. The tab remembers the catalog choice and role only. Repeating the example from the same source counts as unchanged. Cancelling leaves no receipt. Neither operation changes Items.

### Compare sources and resolve conflicts

Import `spans.jsonl` under both `grid` and `harbor`. Filter by **Shared input** and search for `Delta`. The four runs share an input group. Each execution keeps its own source, ID and evidence. For ordinary JSONL, selecting the whole conversation includes the system context in the group. Selecting the user message alone can produce a different group.

Open a conflict and choose **Resolve conflict**. Select a mapping version or OTLP batch and enter a fictional reason. **Record decision** keeps each version available and marks the chosen evidence. **Edit decision** lets you revise it. An exact replay preserves the choice. A changed mapping or conflicting tool result shows the previous reason and asks for a fresh review. Decisions never set a human verdict or change Practice.

### Review a reused input ID

1. In a fresh tab, choose `meters.jsonl`. Keep `/messages` as **Input** and the default ID fields. Select `/result/text` as **Actual response** and confirm it. Choose **Validate full file**, **Simulate import** and **View items**.
2. Choose `extended.jsonl` under the same source. Select `/messages/1/content` as **Input**, keep **Input ID** and unmap **Execution ID**. Review the changed fields and confirm the actual response again. Validate the file and choose **Separate execution** for each match.
3. The summary shows three new runs. Six executions need input ID review because the earlier three include system context. The warning counts affected runs across Items. The four import totals describe the current batch.
4. Filter by **Input ID conflict** and search for `North Pier`. Open a run and use **Compare with** to inspect the other input. If the comparison opens a run outside the filter, **Back to items** restores focus to the last visible run.
5. Reimport `meters.jsonl` with `/messages/1/content` and restore **Execution ID** to `/run~1id~0`. All six runs stay outside input groups while three mapping conflicts remain open. On the first original run, select `rows · v3` and record a reason. The matching pair now shares an input group. Four runs still need review.

### Open an evidence link

The list lives at `#/items` and the wizard at `#/import`. A trace link uses `#/items/{execution}` with an optional `/steps/{step}`. Each ID is URL-encoded separately. For example, after importing spans from `grid`, open `#/items/grid%2Frun-001/steps/span-read-2`. On reload the same URL shows **Example unavailable** because the tab has lost its simulated executions.

An original step link keeps the evidence from the first import. For example, import `meters.jsonl` with **Reference** unmapped. Save the first run's tool link, then reimport with **Reference** set to `/output`. The saved link still shows the original call without the reference. Choose **View latest mapping** to see the added field. Adding a field alone counts as enrichment.

A disputed JSONL execution opens **Compare mappings**. Selecting a version adds `/versions/{number}` before the optional step. An unknown version or a missing step in the requested version shows **Example unavailable** and keeps the URL intact.

After importing `spans.jsonl` and `logs.jsonl` from `grid`, open `grid/run-002`. The logs report a cost. Choose **View spans** to see the original run with unknown cost. Open `grid/run-003` and choose **Inspect logs** or **Inspect spans** to compare conflicting answers. The link `#/items/grid%2Frun-003/batches/logs/steps/span-read-1` stays on the log result even if the decision favors spans. **Compare answers** returns to the available versions. Unknown batches and steps keep the URL and show **Example unavailable**.

## Runtime modes

The Vite preview uses the [fixture adapter](src/ingest/fixture.ts). It reads no files and keeps the simulated imports and practice decisions in the current tab. The [banner](src/layout/DemoBanner.tsx) says what faultbook is and shows the install command for the version in `pyproject.toml`. The installed app does not show it.

The installed app serves the same build from Python. Run `faultbook ui --project my-project` and open the private access link printed in the terminal to import into your workspace. For a sample with no access to your workspace, run `faultbook ui --read-only`. The demo serves one fictional execution and one fictional judge report. It refuses imports and decisions. Both modes bind to the local computer and need no Node.js at runtime. See the [package quickstart](../README.md) for installation.

The [local client](src/local/api.ts) uses types generated from the private FastAPI schema. The service validates whole imports, checks access to each item, and keeps private data outside the application assets.

Evidence history shows supported observations from the contributing files. It does not show every ordered JSONL evidence field or serve the original files. Faultbook records exposure to development evidence shown in authorized comparisons.

## Run locally

To work on the frontend, install Node 26 and npm 11. From the repository root, build and preview the simulated sample.

```sh
cd frontend
npm ci --no-audit --no-fund
npm run build
npm run preview -- --port 4173 --strictPort
```

Open [the judge report](http://127.0.0.1:4173/). For development, run `npm run dev` in `frontend/`. Once dependencies are installed, the app works without internet access while the local server is running.

## Tests

From `frontend/`, install the browser binaries once after `npm ci`. The binaries stay under `node_modules/`.

```sh
PLAYWRIGHT_BROWSERS_PATH=0 npx playwright install --no-shell chromium webkit
```

Run the checks after syncing the Python dependencies from the repository root. The [static browser suite](playwright.config.ts) starts its own production previews. The [local browser suite](playwright.local.config.ts) starts Faultbook with a temporary SQLite project and synthetic imports.

```sh
npm run api:types:check
npm run lint
npm run typecheck
npm test
npm run build
PLAYWRIGHT_BROWSERS_PATH=0 npm run test:browser
PLAYWRIGHT_BROWSERS_PATH=0 npm run test:browser:local
```

If the locked browsers are already installed elsewhere, point `PLAYWRIGHT_BROWSERS_PATH` to that directory. The [npm scripts](package.json) also accept the Vitest and Playwright JSON reporter flags used by CI.

| Case | Check |
| --- | --- |
| Source-specific mappings, large IDs, cancellation and synthetic stress cases | [Fixture adapter](tests/ingest/fixture.test.ts) |
| Replay order, disputed mappings, role history and old evidence links | [Replay tests](tests/ingest/replay.test.ts) and [browser walkthrough](tests/browser/replay.spec.ts) |
| Same-file corrections, reserved replay, shared inputs and conflict decisions | [Identity tests](tests/ingest/identity.test.ts) and [decision walkthrough](tests/browser/decisions.spec.ts) |
| Comparing runs outside a filter and correcting one disputed pair | [Input review walkthrough](tests/browser/inputReview.spec.ts) |
| OTLP batch links, changed tool evidence and confirmation | [Version tests](tests/ingest/versions.test.ts) |
| Invalid routes and missing records | [Route tests](tests/ingest/navigation.test.ts) |
| JSONL mapping, retry, cancellation and reserved summaries | [Import walkthrough](tests/browser/import.spec.ts) |
| OTLP, filtering, navigation history, evidence and offline isolation | [Items walkthrough](tests/browser/items.spec.ts) |
| Same answer, different evidence and consistent counts | [Fixture tests](tests/reports/fixtures.test.ts) |
| Missing, empty, failed or truncated responses and literal markup | [Tool details](tests/trace/evidence.test.tsx) |
| Same-input reveal, deferral, note validation and repeated undo | [Label tests](tests/review/labels.test.ts) and [practice walkthrough](tests/browser/practice.spec.ts) |
| Mode selection, chart scales, both themes and small screens | [Report journey](tests/browser/journey.spec.ts) |
| Keyboard focus, typing, offline navigation and axe scans | [Keyboard walkthrough](tests/browser/keyboard.spec.ts) and [browser checks](tests/browser/checks.ts) |

The static tests use Chromium and WebKit. They block requests outside the static build and check evidence links under a project subpath. The offline walkthroughs check that switching screens issues no requests. The static import stays a simulation with no file picker. The long practice example has 80 calls. Automated scans do not replace a screen reader walkthrough.

### Measure frontend navigation

After building, run `PLAYWRIGHT_BROWSERS_PATH=0 node tests/performance/navigation.ts` on macOS with the local Chromium binary. If the matching browsers are cached elsewhere, use that directory as `PLAYWRIGHT_BROWSERS_PATH` for the measurement and for `./node_modules/.bin/playwright test`.

The [navigation check](tests/performance/navigation.ts) starts a production preview, loads the fleet example and takes the browser offline. It measures typical and long traces separately. Each move checks the requested ID, visible transcript, evidence and span count before allowing a frame for paint. The script reports the cold Items load, 95th percentile per trial and sampled renderer memory. File parsing, storage and server requests are outside this measurement.
