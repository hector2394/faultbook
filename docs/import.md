# Import runs

Faultbook reads OpenTelemetry (OTLP) span and log exports, and ordinary JSONL with one execution per line. For other file formats, [supply a Python reader](python-import.md#read-a-csv-export).

For OTLP messages, a judge can read plain strings and text blocks in `parts` or `content`. Supported blocks include `{"type":"text","content":"8 m"}`, `{"type":"text","text":"8 m"}` and `{"text":"8 m"}`. Use `input_text` for questions and `output_text` for replies when the exporter distinguishes them. A mixed or unfinished reply gives **Missing evidence**. For JSONL, map the exact text field you want the judge to read.

## In the app

1. Choose **Import**, then a file up to 125 MiB and a source name. Use the same source name for every export from the same agent, and for the span and log files of the same runs.
2. Choose how the runs will be used. **Development** and **Challenge cases** are for reading and labeling. **Reserved test** and **Reserved audit** stay hidden.
3. For ordinary JSONL, map the fields using a made-up example row with the same shape, and confirm which field holds the actual response. OTLP files skip this step, even with a `.jsonl` extension.
4. The app moves focus to the validation result. Correct any errors or choose **Confirm import** to save. No run is added before you confirm.

If the file is too large, the app keeps your source and sampling role. Choose a smaller file and try again. Importing the same file again adds nothing. A later file with the same execution IDs fills gaps in the runs you already have.

If the service restarts during an import, upload the file again unless the receipt says it was saved.

### Mapping

If the file already contains a grader’s decisions, [map external verdicts](external-verdicts.md) to keep them hidden until review ends.

Map **Ordered evidence** to an array to read its entries in order. **Private metadata (optional)** keeps extra fields in the project without showing their values. Its paths cannot overlap other mapped fields.

After a successful development import, the app can offer the same mapping for that source. Review the fields and confirm the response again, or choose **Use a new mapping** to start with a blank form. The app checks every row before you can save. When a mapping cannot be reused, the receipt says why.

For development files, the receipt lists up to 20 validation errors with line numbers. Reserved files show counts only. If a project holds reserved runs and faultbook cannot tell which run an invalid row belongs to, it also shows counts only.

### Duplicate JSONL rows

Check the execution count before you confirm. If the warning says line 12 repeats line 7, compare those lines in your original export. You can cancel and correct the file or continue. The receipt keeps the same counts and up to 20 line pairs. Faultbook hides this summary for files containing reserved runs.

A duplicate repeats a whole JSON object with the same mapped execution ID in this file. Spacing and key order can differ. Different evidence for one execution stays available for review. Reruns with new IDs, IDs from different sources and OpenTelemetry spans do not trigger this warning.

For example, 20 rows can describe 19 executions and one repeated record. The file alone cannot tell you which execution you expected instead. Compare it with your source. Each row without a mapped execution ID counts separately, even if the input ID matches. Faultbook cannot check those rows for duplicates.

### Reserved runs

A reserved import returns counts and nothing else. A rerun of a reserved question stays reserved, even if a later file is imported as Development. If you had already opened that run, it becomes unavailable and its history records that you saw it.

A single user message with one text block shares the reservation of the same plain question. The message and the block can each appear on their own or in a list. System instructions and extra fields can distinguish requests. When one ADK agent hands over to another, the messages before the first quoted agent count as a request too. Faultbook checks existing projects when you open them and keeps the original evidence. Sharing a reservation never merges the runs.

Challenge cases are hand-picked, so they cannot estimate how often a failure happens. The app has no option to declare a random sample. The local API accepts one with its population and procedure, but refuses it for a file already imported as Challenge under the same source. Faultbook does not check that a sample is representative.

### Browse and compare

In **Items**, search the input and producer ID previews or the source. You can also filter by outcome, **Conflict** or **Needs review**. Choose **Search** to apply changes before paging. If the producer ID is missing or too large to preview, the list shows the trace number instead.

Search brings the first match into focus. Use J and K or the arrow keys to move and Enter to open a run. **Back to items** returns to the same row. Each page shows up to 25 development runs. Listing a run counts as seeing it.

A run shows every call with its full input and result. If a trace holds more than two million characters or 512 calls, the page says that some evidence is missing. Ordered evidence from a JSONL row has the same character limit.

Open **Evidence history** to see what each file contributed. Open **Review evidence** to choose between conflicting values, or to say whether two similar rows are one run or two. A reason is required, and the original values stay in history. A step's status and outcome cannot be changed alone, because that could misstate the tool result. If a comparison is too large to show, it stays read-only.

## Prepare a JSONL file

The [JSONL reader](../src/faultbook/ingest/jsonl/reader.py) expects one UTF-8 object per line. Map the full input and confirm the actual response with JSON Pointers such as `/messages` and `/result/text`. Map reference answers separately. When mapping `/result/text`, a null `result` leaves the response and its sibling fields absent in both templates and imported rows. A row without a response needs an explicit execution error or a missing flag set to `true`. The combined UTF-8 size of the indexed evidence paths in one row cannot exceed 8 MiB. An unpaired surrogate counts as its six-byte JSON escape. If any line fails validation, correct the file or mapping and retry the whole import. Validation counts each oversized line once and continues so the report can include later errors. The import stops if reading fails or the reader cannot rewind after checking the format.

Use a synthetic template to pick fields. A development preview requires a verified file and clearance for the exact line. Reserved previews show only counts. Each judge or export field needs approval for that source and mapping. A shared path must distinguish object keys from array indexes at every step. Keep large numeric IDs as integers or strings. The reader rejects decimals that would lose precision in storage.

The reader recognizes OTLP before offering field selection, including a formatted first document and leading blank lines. A nonseekable stream can buffer up to 16 MiB or 65,536 lines for this check.

Each JSONL line can use up to 1 MiB including the line ending, 65,536 JSON values including the root, 64 levels below the root and 4,096 characters per escaped pointer. Exceeding a limit rejects the import. The picker shows up to 256 fields and 256 changed paths. A truncated preview still counts changes across the entire accepted row.

## Private workspace

Each project stores `faultbook.db` and the original bytes in `raw/` under `~/faultbook/<project>/`. Set `FAULTBOOK_HOME` or pass `home=` to choose another workspace. Keep it private. The database and raw files contain reserved inputs.

Use input and workspace directories owned by your account or the system. Faultbook rejects user-created links in these paths and shared writable parents unless the sticky bit protects their entries, as in a system temporary directory. Project directories and database files must be owner-only. Database links are rejected.

On Windows, start with the default folder under your user profile. Use a fixed local drive that supports file permissions. Faultbook checks ownership and access lists, including permissions inherited by new files. It accepts access for your account, the system and administrators. It rejects junctions, other reparse points and folders where another user can replace part of the path.

On macOS, faultbook checks for access control entries that grant permissions. On Linux, it checks for access or default ACLs. If a folder is shared, choose a private location. Faultbook leaves existing permissions unchanged.
