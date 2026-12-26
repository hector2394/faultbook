# Review runs

Label development runs by hand, group the failure notes into failure modes, then label each mode separately.

## Three passes

Open **Review** in the local workspace. The queue shuffles new inputs and keeps executions from the same input together within each addition. Test and audit items stay out of all three passes.

On a narrow screen, use **Jump to decision** and **Back to evidence** to move between the two panels. Expand a call to read a shortened name in full. Press E to expand or collapse the whole trace. Tab to a scrollable value and press Up, Down, Page Up or Page Down to read it. Left and Right change runs.

1. In **Outcome**, choose Pass (P), Fail (F) or Defer (D). A failure needs a note about the first problem. Link a tool call when relevant. Use J and K to navigate and U to undo the last active label.
2. In **Group notes**, create a failure mode with a decision rule and contrasting examples. Search for a phrase or filter by mode. Use Space to toggle a focused checkbox and Page Down to scroll past a long note. Choose **Inspect trace** to open the execution. Press Tab there to reach **Back to items**. Grouping and export apply only to checked notes in the current results. Saving a group clears only the checkboxes you submitted. Hidden notes and notes you check during the save stay selected. Export examples only if you can store their evidence and review history safely. These hand-picked examples cannot establish a failure rate.
3. In **Failure modes**, choose a rubric and mark the issue Present (P), Absent (F) or Unreviewed (D). A passing answer can still have a tool failure. Changing the rule or examples starts a new revision. Renaming a mode keeps its labels.

If another save blocks the queue or the connection drops while loading a trace, press Enter on **Try again** once the server is available. The button keeps keyboard focus if the retry fails. This reloads the queue or trace without submitting a label. Save or discard a draft before changing traces or rubrics. If a save fails, the draft stays open so you can retry.

If evidence conflicts or Faultbook cannot check it for conflicts, you can defer the execution or leave a mode unreviewed. Choose **Review evidence** to inspect the available choices. If another save is running, your choice and reason stay beside **Save decision**. Wait for the other save to finish, then try again. If the evidence changed or the app cannot confirm the save, choose **Reload evidence** and check the recorded decisions first. Return to **Review** after resolving conflicts to record a verdict.

Decisions stay in the local project. The browser remembers queue positions and filters when local storage is available. If preferences cannot be loaded or saved, Review shows a warning and you can keep labeling. If another tab changes the review, reload before saving again. If this happens during export, the download stops. Reload and select the examples again.

Opening an older project upgrades its database to version 26. Back up the project first if you need to reopen it with an older release.
