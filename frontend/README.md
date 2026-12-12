# faultbook frontend

Why did the judge pass an answer with no supporting evidence? Open **Review trace** and inspect call 2. Choose **Compare other run** to see how two retries led to the same 42 MWh answer. **Overview** keeps the selected failure mode and links back to its **Judge report**.

All traces, verdicts and study figures are fictional. The app serves its own fonts and assets. It makes no model calls and needs no credentials.

The judge report shows observed counts for paired verdicts. A missing verdict means no response was recorded. Empty replies and invalid verdicts count as failures. If validation is incomplete, both error rates stay inconclusive and the plots omit confidence intervals. Complete examples show each interval against its own preset limit.

## Architecture

![Practice labels stay in Review. Development traces supply the report preview and transcript. Only aggregate counts and intervals feed the study figures.](assets/architecture.svg)

- **[Sample](src/fixtures/sample.ts)** supplies precomputed results. The 100 locked inputs, 400 rate-sample inputs, 100 human-only labels and 50 fresh observations describe separate samples. Only totals and intervals appear for those samples.
- **[Review](src/review/ReviewPage.tsx)** shows saved development decisions or an editable practice queue. Press `?` for shortcuts. Number keys switch modes outside Practice. In Practice they leave the current item selected. A failed answer needs a note. Defer leaves the run unresolved. Reveal the judge only after labeling every run for the same input.
- **[Practice history](src/review/labels.ts)** stays in the current tab until reload or **Reset practice**. Undo records a reversal. Editing after reveal marks a decision as informed. Practice never changes the reports.

For Step 2, replace the fixture input at [the entry point](src/main.tsx) with a mapping from generated OpenAPI types to the [trace fields](src/model.ts). Keep the input ID for grouping, the execution ID for selection and the call ID for the evidence link. Preserve missing responses, errors, empty rows and truncated returns separately.

Mount [Transcript](src/trace/Transcript.tsx) with `useCalls(trace)` and key the view by execution ID. It renders [ToolDetails](src/trace/ToolDetails.tsx) without requiring labels or predictions. Connect [TraceNavigation](src/trace/TraceNavigation.tsx) to the imported list and reuse [hash navigation](src/layout/navigation.ts) for selection. Keep the report calculations in Python. The practice reveal is a UI exercise. Future imports must exclude reserved records and unreleased predictions before data reaches the browser.

## Run locally

Tested with Node 26 and npm 11. From the repository root, install the locked dependencies and run the production preview.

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

Run the checks in order. Playwright starts its own production preview on port 4174.

```sh
npm run lint
npm run typecheck
npm test
npm run build
npm run test:browser
```

| Case | Check |
| --- | --- |
| Same answer, different evidence and consistent counts | [Fixture tests](tests/reports/fixtures.test.ts) |
| Missing, empty, failed or truncated responses and literal markup | [Tool details](tests/trace/evidence.test.tsx) |
| Same-input reveal, deferral, note validation and repeated undo | [Label tests](tests/review/labels.test.ts) and [practice walkthrough](tests/browser/practice.spec.ts) |
| Mode selection, chart scales, both themes and small screens | [Report journey](tests/browser/journey.spec.ts) |
| Keyboard focus, typing, offline navigation and axe scans | [Keyboard walkthrough](tests/browser/keyboard.spec.ts) and [browser checks](tests/browser/checks.ts) |

The browser tests use Chromium and WebKit. They block requests outside the local static build, disconnect the browser after the first page loads for the keyboard walkthrough and check that switching screens issues no requests. The long practice example has 80 calls. Automated scans do not replace a screen reader walkthrough.
