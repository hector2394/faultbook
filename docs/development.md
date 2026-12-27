# Development

How to check a change and build the package.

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

Run the [frontend checks](../frontend/README.md#tests) first. Use the same `frontend/dist` produced by those checks to build the distributions:

```sh
uv run --offline --locked python -m scripts.check_package --out-dir dist/package
```

The build checks every archive member, including the frontend assets, migrations and licenses. It installs the direct wheel and the wheel rebuilt from the source archive in separate offline environments outside the checkout. Each installation launches both app modes, checks the responses and runs the ingest suite. The command keeps verified archives under `dist/package`. From a Python environment, install the wheel with `python -m pip install dist/package/dist/faultbook-*.whl`. On a disconnected machine, install the runtime dependencies from a local wheel cache first.

[CI](../.github/workflows/ci.yml) runs Python 3.12 and 3.15, the separate ADK suite and both package installs. The Windows job takes the wheel and source archive that passed on Linux. It installs the wheel and a second wheel built from the source archive. Each installation opens both app modes, imports and replays the [sample batches](compare.md) and checks that a local command and its children stop after a timeout or forced exit.

To repeat the Windows checks locally, put the two archives in `dist/package/dist` and run `uv run --locked python -m scripts.check_windows`. This command never creates a user account.

The Windows CI job adds `--check-second-account` on a disposable GitHub-hosted runner. It creates a temporary account, checks that it can read a shared file but cannot read, change or delete private files, then removes the account.

The frontend job checks generated API types and builds the app once. Chromium runs the static demo and the local import workflow against that build, with only loopback available. See the [frontend test commands](../frontend/README.md#tests) to run the checks locally.

The `required` job needs first-attempt results from every suite. Missing, skipped, empty or retried runs cannot clear the gate. Use `actionlint` to check workflow syntax locally. The Python suite checks coverage separately for a random sample and a fixed batch with ten failures.

## Refresh the fictional reports

Edit the scenarios in [the report generator](../scripts/demo_reports.py), then run `uv run --offline --locked python -m scripts.demo_reports`. The generator scores fictional observations and writes the figures used by the static demo. Run the same command with `--check` to detect stale figures without changing them. CI runs that check before building the frontend.

## ADK example

The example uses its own environment. Its [workspace helper](../examples/adk-case-study/src/_workspace.py) links to the same standard-library file as the importer. Keep that link intact when checking out the repository. The isolated test runner copies the helper into its temporary project and rejects unexpected Python source links.

Run `python3 scripts/check_adk.py` from the root. It copies only Python sources, tests and dependency files into a temporary directory, creates synthetic question sets, and syncs the example's own lockfile with Python 3.13. GitHub Actions also compares the shipped fixtures with those generated examples and fails if either file is missing or changed. Local checks leave existing question files untouched. The runner then runs Ruff, strict Pyright and pytest. With dependencies cached, run `UV_OFFLINE=1 PYRIGHT_PYTHON_IGNORE_WARNINGS=1 python3 scripts/check_adk.py` to keep setup offline too.

## Run the app from a checkout

[Build the frontend](../frontend/README.md#run-locally), then start the service from the repository root:

```sh
uv run --locked python -m faultbook.api --home "$HOME/faultbook" --project preview --frontend frontend/dist
```

Open the link printed in the terminal. It works until the service stops. If the project database is replaced while the service runs, restart it and open the new link.

To test the import flow in a browser with a temporary project, run this from `frontend/`:

```sh
npm run build
PLAYWRIGHT_BROWSERS_PATH=0 npm run test:browser:local
```

## Publish the demo

Before the first run, open **Settings**, choose **Pages** and set the source to **GitHub Actions**.

Publish the demo again after each release, so the page shows the new install command. In GitHub, open **Actions**, choose **Publish demo** and select **Run workflow** on `main`.

The [workflow](../.github/workflows/demo.yml) builds the static demo and replaces the [public page](https://hector2394.github.io/faultbook/). It stops before publishing if the wheel for the version in `pyproject.toml` has no release yet, and the old page stays up.
