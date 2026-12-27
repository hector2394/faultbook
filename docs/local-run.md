# Run selected inputs again

When you have two saved exports, [compare them directly](compare.md). Use this optional command when you have a local program and want fresh results for specific requests. The browser never starts a program. You choose the executable and confirm in your terminal.

**Only run software you trust.** The program runs with your account's permissions. It can read files, contact services and spend money. Faultbook passes a system search path and, on Windows, `SystemRoot`. It leaves out API keys and other environment variables. Your program may still find credentials on disk. Keep secrets out of the command line, inputs and results.

## Try it offline

From a [development checkout](development.md#run-the-app-from-a-checkout), open a project named `preview`. Import [before.jsonl](../examples/quickstart/before.jsonl) using the [comparison mapping](compare.md). The example program uses a fictional meter and needs no credentials.

1. In **Items**, open the execution for *Read the total*. Expand **Run this input locally**. Copy the 32-character item key after `--item`. It also appears at the end of the item link.
2. In another terminal at the repository root, replace ITEM_KEY below. Use the same `--home` as the app if you chose a custom workspace.
3. Check the number of inputs and type `RUN`. Any other answer cancels the command.
4. Refresh **Compare** and choose the original file and the batch named in the receipt. Open **Recovered** to see where the timeout changed to a reading.

```sh
uv run --offline --locked faultbook run --project preview --item ITEM_KEY -- \
  "$PWD/.venv/bin/python" -I examples/quickstart/meter.py
```

In PowerShell, use the Windows executable path on one line.

```powershell
uv run --offline --locked faultbook run --project preview --item ITEM_KEY -- "$PWD\.venv\Scripts\python.exe" -I examples/quickstart/meter.py
```

For a [regression pair](review.md#regression-pairs), expand **Run both inputs locally** and use `--pair PAIR_ID` in place of `--item ITEM_KEY`. Refresh **Regression pairs**, open the new batch and judge the two attempts. You can also repeat `--item` for different input IDs from one source. Each selection needs a known execution, a stable input ID and one complete mapped request. Resolve disputed evidence first. Test, audit and retired inputs are unavailable.

## Connect your program

After `--`, supply an absolute executable path followed by its arguments. Faultbook starts it once per input in the current directory. It passes only the mapped request and its ID on standard input as one UTF-8 JSON object. Check that the input itself contains no sensitive information. References, labels, prior answers and rules stay in the project.

```json
{"input_id":"meter","input":"Read the total"}
```

Write one JSON object to standard output and exit successfully. Use exactly one outcome. Add a list of ordered evidence entries if useful.

```json
{"response":"42 MWh","evidence":["connect","42 MWh"]}
```

Use `{"error":"timeout"}` for an observed failure or `{"missing":true}` for an unavailable result. A response must be non-null. An error needs a nonempty string. Faultbook assigns fresh execution IDs. The batch is a hand-picked challenge and requires its own review.

Each invocation has 60 seconds. Both standard output and the combined JSONL row must fit within 1 MiB. A nonzero exit, timeout, invalid result or changed selection stops the run. There are no automatic retries. Faultbook records which inputs it released to the program and imports only a complete batch. It discards standard error. Check for any work the program already performed before running again.
