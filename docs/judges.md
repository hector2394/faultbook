# Run local checks

A judge decides whether a run shows one failure mode. The checks in this guide run on your computer and make no model calls. To send selected evidence to a local or remote model, see [Use a model as the judge](paid-judge.md).

## From draft to result

Open **Review** and choose **Judges**. If the project has no failure modes, save one in **Group notes** first. For example, a meter reading might require the text `MWh`.

1. Choose a saved mode. Check its current rule and the pass and fail examples you approved when saving the rubric. Keep those examples separate from development traces. On a narrow screen, the rule and **Development preview** appear below the editor, before past results.
2. Select **Required text in each field** and enter `MWh`. Keep **Actual answer** selected. For JSONL, check each source and path, then choose **Approve selected JSONL fields**. Changing the selection or mapping requires fresh approval. Choose a development trace and **Preview exact payload** to see the rule and selected evidence. Instructions can use each selected placeholder once, such as `{answer}`. Imported braces stay literal. Rendered instructions are for review only. Only the packaged check determines the verdict.
3. Give a reason and choose **Save draft**, then **Freeze revision**. Run the frozen check on all eligible development traces. Resolve conflicts in Items first.
4. Record an outcome and a decision for every mode on every run of the same input. Defer and Unreviewed keep predictions hidden. Choose **Reveal result** to move focus to the verdict and its reason. Follow the trace link to inspect the evidence.

The text checks accept plain strings. For OpenTelemetry runs, **Input** is what the user wrote before the first model call and **Actual answer** is the text of the last one. A run has no answer if it ends in a tool call, or if its last reply failed, was cut off or holds anything besides text. Each model call must also continue the messages of the one before. The next agent can also take over the same question through `transfer_to_agent`, the handoff tool of Google's Agent Development Kit (ADK). If a run mixes in other calls, such as one that writes a chat title, faultbook reports missing text instead of guessing. The question is also missing when a run answers a follow-up in a longer chat. The character limit adds the lengths of all selected fields. A check returns **Missing evidence** when the available evidence cannot settle the verdict. **Check error** means the check raised an exception. Both count toward **Unsuccessful checks** once revealed. Neither counts as a failed verdict. If loading stops or **Run status unknown** appears, choose **Retry loading judges** to refresh progress without starting another run.

When you upgrade from 1.0.0, save and freeze a new revision for judges that read inputs, answers or tool results. The rules for reading those fields changed in 1.1.0. Previous reports stay available, but interrupted blind tests with the old rules cannot resume. Judges that only count tool errors can keep their existing revisions.

Judges frozen in 1.1.0 keep working and read the same evidence as before. To let one read ADK handoffs, or ADK tool results whose requests have no call ID, save and freeze a new revision. A handoff run imported in 1.1.0 or earlier still shows an input conflict. Open **Review evidence** on that run and choose the first agent's input.

Editing a frozen judge starts a new draft. Save or discard your changes before following a trace link. Open **Revision history** to compare versions. A changed rubric or development batch requires a new freeze. Renaming a mode leaves the judge unchanged. The project keeps earlier results and the original decisions across reruns of an input. Review history marks labels recorded after the first reveal as informed by the judge. When inputs are linked, the earliest reveal across them applies. Restarting the server marks unfinished runs interrupted. Start a new run to try again. A model judge continues with the runs it has not read.

The [packaged checks](../src/faultbook/judges/checks.py) run offline. They accept no scripts or module paths. Protected JSONL paths, reference fields, review notes, human decisions and reserved traces stay outside the payload. These development results do not establish judge accuracy. To measure it, [test the frozen judge blind](blind-tests.md).

## Checks that read a whole run

These checks select their own evidence.

### Recorded tool errors

Set **Allowed errors** to the number of failed calls you accept. Every failure counts, even when a later attempt succeeds. In **Review**, you can pass the answer in **Outcome** and mark a tool failure **Present** in **Failure modes**.

For example, a failed SQL query followed by an empty lookup with no status means one or two errors. With zero allowed, the check fails. With one allowed, it returns **Missing evidence**. With two allowed, it passes. A recorded success can return no rows. An empty result alone leaves that call's outcome unknown.

The preview shows an exact count when possible. Otherwise it shows the confirmed minimum and, if all calls are accounted for, the maximum including unknown outcomes. A missing call leaves the upper bound open. Only the minimum can then settle a failure. No recorded tools, unreadable evidence or a truncated result without a known outcome still prevents a verdict.

Each tool request needs its own later call. An earlier lookup and a later call with a different ID cannot account for one request. When an ID is absent, Faultbook can match a later call by tool name.

A matching retry means a later successful call to the same tool with identical recorded arguments and clear, nonoverlapping timing. A different tool or changed arguments can still help the agent answer. Review shows that later success without claiming a retry. Check factual support separately.

Tool-error revisions frozen under versions 2 and 3 still require exact counts. Preview shows the current check. Save and freeze a new revision to use version 4. Previous results stay as recorded.

### Measurement matches the tool result

Choose this check for a direct lookup such as `112 Mt`. It compares the signed number and unit together. A reply of `112.0 Mt` passes against `112 Mt`. Replies of `113 Mt`, `-112 Mt`, `112 kg` and `112` fail. In a simple list such as `112 Mt and 113 Mt`, one clear mismatch fails the answer.

The check reads a literal measurement or a structured `value` and `unit` from successful tool results. It also reads records in `rows` or `points` and tables with named columns. A series can supply the unit for its points. Where present, the country or entity, indicator and year must match the question. The question selects the row. Its numbers, tool arguments, row counts and failed calls cannot supply a value.

Use a decimal point and commas for groups of thousands. Units are case sensitive. When the result spells out `million tonnes (Mt)`, either the name or the supplied abbreviation works. The check does no arithmetic or unit conversion. A possible rounding difference within half the last written place, a change in both unit and value, or an unclear result goes to **Missing evidence**.

Keep the question to one direct lookup in plain English. Multiple years, combined totals, a partial country name or a row count that disagrees with the returned rows can prevent a verdict. The check skips numeric strings longer than 128 characters.

A numeric claim fails when the requested lookup returned no rows. If the question asks about North and the only lookup was for South, the check returns **Missing evidence** even if South returned no rows. An unmatched tool request, a missing result, a failed call with no usable alternative, conflicting readings or an answer outside the supported format also gives **Missing evidence**.

Ordinary JSONL has no recorded tool results. Review prose, calculations and ambiguous matches by hand. See the [scripted comparison](case-study.md#current-checks-on-the-same-traces).

### Numbers match the tool results

This check fails an answer with a number that is in neither the question nor a successful tool result. The reason names up to ten of them. Values are compared, so 112 matches 112.0 and 1,120 matches 1120. Tool arguments and failed results do not count as evidence. After an empty lookup, a number that is not in the question fails. An answer without numbers passes.

The check reads a comma as a thousands separator and a point as a decimal one. It skips signs, the numbers of a list that starts at 1, and digits that follow a letter, as in CO2.

A correct answer can still fail if it contains:

- A converted unit or a percentage, such as 50% for 0.5.
- A rounded value.
- A total, average or difference the agent worked out.
- A number from the agent's instructions, or one that is part of a name or an ordinal, such as Route 66 or 21st century.

A wrong answer can still pass if its number appears elsewhere in the results, such as a year or a row count. A comma can also separate two values, so 120 passes against 1,120. The check also misses a wrong sign and numbers written as words.

Every tool call needs a recorded result. Ordinary JSONL has none, so those rows always get **Missing evidence**.

### Run ends with a reply

This check fails a run that finished without answering the user. In JSONL, that means an empty response in the field you confirmed. An error, a null or a missing response is **Missing evidence**.

For OpenTelemetry, a readable final answer passes. A run fails only if the trace shows both of these:

- One outermost span covers all the others and has ended without an error, and nothing starts after the last model or tool call. A trace that was cut off lacks that span.
- The last model call ended normally with an empty message, or asked only for tools that all have a recorded outcome.

Anything less certain is **Missing evidence**, and the reason says why. Examples are a side call, a last reply that failed or hit a limit, and a failed tool call that asks for approval. The same goes for a last tool call whose name suggests a handoff or an answer, such as `transfer_to_agent` or `final_answer`.

A run can fail by mistake if:

- Its last tool shows the result straight to the user.
- Its last tool is waiting for approval but reports no error.
- It hands over through a tool with another kind of name.
- The export lost the span that held the reply.

A run can pass by mistake if the trace stores the model's private reasoning as ordinary text, as ADK does.
