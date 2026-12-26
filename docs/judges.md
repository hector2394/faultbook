# Run local checks

A judge decides whether a run shows one failure mode. The checks in this guide are packaged Python code that runs on your computer and makes no model calls. To ask an OpenAI model instead, see [Use a paid model as the judge](paid-judge.md).

## From draft to result

Open **Review** and choose **Judges**. If the project has no failure modes, save one in **Group notes** first. For example, a meter reading might require the text `MWh`.

1. Choose a saved mode. Check its current rule and the pass and fail examples you approved when saving the rubric. Keep those examples separate from development traces. On a narrow screen, the rule and **Development preview** appear below the editor, before past results.
2. Select **Required text in each field** and enter `MWh`. Keep **Actual answer** selected. For JSONL, check each source and path, then choose **Approve selected JSONL fields**. Changing the selection or mapping requires fresh approval. Choose a development trace and **Preview exact payload** to see the rule and selected evidence. Instructions can use each selected placeholder once, such as `{answer}`. Imported braces stay literal. Rendered instructions are for review only. Only the packaged check determines the verdict.
3. Give a reason and choose **Save draft**, then **Freeze revision**. Run the frozen check on all eligible development traces. Resolve conflicts in Items first.
4. Record an outcome and a decision for every mode on every run of the same input. Defer and Unreviewed keep predictions hidden. Choose **Reveal result** to move focus to the verdict and its reason. Follow the trace link to inspect the evidence.

The text checks accept plain strings. For OpenTelemetry runs, **Input** is what the user wrote before the first model call and **Actual answer** is the text of the last one. A run has no answer if it ends in a tool call, or if its last reply failed, was cut off or holds anything besides text. Each model call must also continue the messages of the one before. If a run mixes in other calls, such as one that writes a chat title, faultbook reports missing text instead of guessing. The question is also missing when a run answers a follow-up in a longer chat. The character limit adds the lengths of all selected fields. The tool check counts recorded errors, including errors followed by a successful retry. Missing text or incomplete tool evidence produces **Missing evidence**. **Check error** means the check raised an exception. Both count toward **Unsuccessful checks** once revealed. Neither counts as a failed verdict. If loading stops or **Run status unknown** appears, choose **Retry loading judges** to refresh progress without starting another run.

If a model judge used tool results before the change to how faultbook reads function calls, save and freeze a new revision. Previous reports stay available. An interrupted blind test with the old rule cannot resume.

Editing a frozen judge starts a new draft. Save or discard your changes before following a trace link. Open **Revision history** to compare versions. A changed rubric or development batch requires a new freeze. Renaming a mode leaves the judge unchanged. The project keeps earlier results and the original decisions across reruns of an input. Review history marks labels recorded after the first reveal as informed by the judge. When inputs are linked, the earliest reveal across them applies. Restarting the server marks unfinished runs interrupted. Start a new run to try again. A paid judge continues with the runs it has not read.

The [packaged checks](../src/faultbook/judges/checks.py) run offline. They accept no scripts or module paths. Protected JSONL paths, reference fields, review notes, human decisions and reserved traces stay outside the payload. These development results do not establish judge accuracy. To measure it, [test the frozen judge blind](blind-tests.md).
