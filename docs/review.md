# Review runs

Label development runs by hand, group the failure notes into failure modes, then label each mode separately.

## Three passes

Open **Review** in the local workspace. The queue shuffles new inputs and keeps executions from the same input together within each addition. Test and audit items stay out of both passes.

On a narrow screen, use **Jump to decision** and **Back to evidence** to move between the two panels. Press E to expand or collapse the trace. To read a long value with the keyboard, tab to it and use the arrow keys.

1. In **Outcome**, choose Pass (P), Fail (F) or Defer (D). A failure needs a note about the first problem. Link a tool call when relevant. Use J and K to navigate and U to undo the last active label.
2. In **Group notes**, create a failure mode with a decision rule and contrasting examples. Select notes and add them to one or more modes. With a filter active, grouping and export apply only to checked notes in the results. Export selected examples only if you can store their evidence and review history safely. These hand-picked examples cannot establish a failure rate.
3. In **Failure modes**, choose a rubric and mark the issue Present (P), Absent (F) or Unreviewed (D). A passing answer can still have a tool failure. Changing the rule or examples starts a new revision. Renaming a mode keeps its labels.

If another save blocks the queue or trace, choose **Try again** when it finishes. Save or discard a draft before changing traces or rubrics. If a save fails, the draft stays open so you can retry.

If evidence conflicts or Faultbook cannot check it for conflicts, you can defer the execution or leave a mode unreviewed. Choose **Review evidence** to inspect the available choices. Return to **Review** after resolving conflicts to record a verdict.

Decisions stay in the local project. The browser remembers queue positions and filters when local storage is available. If preferences cannot be loaded or saved, Review shows a warning and you can keep labeling. If another tab changes the review, reload before saving again. Opening a project upgrades its database to version 24. Keep a backup before upgrading if you need to reopen it with an older release.
