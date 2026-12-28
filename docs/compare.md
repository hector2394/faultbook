# Compare saved runs

The two fictional batches below each contain two completed requests. The total hides a regression on one input and a recovery on another.

1. In **Import**, choose [before.jsonl](../examples/quickstart/before.jsonl). Set the source to `meter` and keep the development role.
2. Use the template and field paths below. Confirm the response field, validate and import. Repeat with [after.jsonl](../examples/quickstart/after.jsonl) and the same source.
3. In **Compare**, choose the files in that order. Select **Regressed** to find the count request that now fails. Select **Recovered** and expand **Compare recorded evidence** to see where the timeout changed to a reading.
4. Open either execution to check the full record. Use Back to keep the comparison. The unit changed wording and both requests completed. Decide whether the answer is right in **Review**.

```json
{"input_id":"sample","run":"sample-1","input":"Question","result":"Answer","calls":["example"]}
```

| Field | Path |
| --- | --- |
| Input | `/input` |
| Actual response | `/result` |
| Execution error | `/error` |
| Input ID | `/input_id` |
| Execution ID | `/run` |
| Ordered evidence | `/calls` |

## Which attempts count

Choosing both batches marks every input in the totals as seen, including unpaired inputs and rows on other pages. Filters only change which rows you see. Keep any inputs you plan to use for a blind test in a separate test batch from the start.

Use a permanent ID for the input and a fresh execution ID for each attempt. A numeric ID and a string containing the same digits are distinct. File order and similar prompt text never establish a match. If several attempts qualify, select one on each side. Those choices last until you change batches or reload the page.

Only pairs with distinct executions and a response or explicit error on both sides enter the completion counts. Mark a skipped JSONL result with a mapped **Missing outcome** boolean. An absent counterpart, a missing result, a repeated execution and unresolved evidence stay separate. With OpenTelemetry, Faultbook checks the last model call in a single recorded turn. An incomplete turn cannot establish success.

The first difference compares ordered entries by position within each file. An inserted call can shift all following entries. Open the execution links to inspect additional evidence from later exports. Human labels describe the current execution and can change after another review.

## OpenTelemetry

The importer reads the stable input ID from the `case_study.question_id` attribute and uses the trace ID for the execution. A conversation ID alone cannot pair two runs. Keep the same question ID across exports and use a new trace ID per attempt.

Expand **Compare recorded evidence** to open both calls at the first change in tool name, result or failure status. Check the arguments and results together. A change to arguments alone can leave a result unchanged.

Faultbook checks tool requests against the recorded calls by ID. If an ID is absent, or is a placeholder such as `lookup_0` from Google's Agent Development Kit, the tool names must match. A single call can only satisfy one request. Faultbook withholds the first difference if a requested call is missing, a result is absent or truncated, or the start times cannot establish the order. Open each execution to check the original evidence. An export that omits both the request and its result can leave a gap that Faultbook cannot detect.
