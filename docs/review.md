# Review runs

Label development runs by hand, group the failure notes into failure modes, then label each mode separately.

## Three passes

Open **Review** in the local workspace. The queue shuffles new inputs and keeps executions from the same input together within each addition. Test and audit items stay out of all three passes.

Read **Question** and **Final answer** before opening the tool calls. For JSONL, these come from the input and actual response you mapped. For OTLP, Review shows the user's question and the last model call's reply when the calls form one conversation and the reply is complete text. If the run ends with a tool request, Review marks the answer as missing. A notice marks shortened text. Inspect the trace if the evidence is ambiguous or incomplete. Reference answers stay out of the queue.

After a failed tool call, look below the answer for a [matching retry](judges.md#recorded-tool-errors). A later success with different arguments may still have helped. Check the answer against the returned evidence before you label it.

On a narrow screen, use **Jump to decision** and **Back to evidence** to move between the two panels. Expand a call to read a shortened name in full. Press E to expand or collapse the whole trace. Tab to a scrollable value and press Up, Down, Page Up or Page Down to read it. Left and Right change runs.

1. In **Outcome**, choose Pass (P), Fail (F) or Defer (D). A failure needs a note about the first problem. Link a tool call when relevant. Use J and K to navigate and U to undo the last active label.
2. In **Group notes**, create a failure mode with a decision rule and contrasting examples. Search for a phrase or filter by mode. Use Space to toggle a focused checkbox and Page Down to scroll past a long note. Choose **Inspect trace** to open the execution. Press Tab there to reach **Back to items**. Grouping and export apply only to checked notes in the current results. Saving a group clears only the checkboxes you submitted. Hidden notes and notes you check during the save stay selected. Export examples only if you can store their evidence and review history safely. These hand-picked examples cannot establish a failure rate.
3. In **Failure modes**, choose a rubric and mark the issue Present (P), Absent (F) or Unreviewed (D). A passing answer can still have a tool failure. Changing the rule or examples starts a new revision. Renaming a mode keeps its labels.

If another save blocks the queue or the connection drops while loading a trace, press Enter on **Try again** once the server is available. The button keeps keyboard focus if the retry fails. This reloads the queue or trace without submitting a label. Save or discard a draft before changing traces or rubrics. If a save fails, the draft stays open so you can retry.

If evidence conflicts or Faultbook cannot check it for conflicts, you can defer the execution or leave a mode unreviewed. Choose **Review evidence** to inspect the available choices. If another save is running, your choice and reason stay beside **Save decision**. Wait for the other save to finish, then try again. If the evidence changed or the app cannot confirm the save, choose **Reload evidence** and check the recorded decisions first. Return to **Review** after resolving conflicts to record a verdict.

Decisions stay in the local project. The browser remembers queue positions and filters when local storage is available. If preferences cannot be loaded or saved, Review shows a warning and you can keep labeling. If another tab changes the review, reload before saving again. If this happens during export, the download stops. Reload and select the examples again.

Before opening an older project in 1.1.0, stop faultbook and back up the entire [workspace](import.md#private-workspace). Opening the project upgrades its database to version 30. Older releases cannot open the upgraded database.

## Regression pairs

A regression pair checks a fix and a behavior you want to keep. For example, an answer that omitted kWh should include the unit on the next run. A similar question that asks for MWh should still get MWh.

1. In **Review**, mark the first execution Fail and the second Pass. Both must have stable input and execution IDs. Use two different inputs from the same source.
2. Open **Regression pairs** and choose **New pair**. Select the failure and passing contrast. Write the decision rule, the improvement you expect and what must keep working. Choose **Save pair**.
3. [Import a later batch](import.md) with the same input IDs and fresh execution IDs, or [run the pair locally](local-run.md). In the pair, select the batch and choose **Open check**. Choose an attempt if there are several.
4. Inspect the new evidence and decide each outcome. Both must pass for the pair to pass. An explicit error cannot pass. Defer missing or disputed evidence. The system keeps a missing counterpart open until you supply a complete batch.
5. Use **Revise rule** to change the requirement and explain why it changed. Check both outcomes again. **Previous rules** keeps earlier rules and any reasons recorded with them. If the original labels change or the evidence becomes restricted, the pair leaves the active collection.

**Preview export** shows every field in the downloadable rule. Check the wording for sensitive details. The file contains the pair ID, revision, challenge designation, rule and expectations. The original input IDs, responses, notes, revision reasons and histories stay local.

These hand-picked challenges have their own decisions. They never enter a blind test report or estimate a population failure rate.
