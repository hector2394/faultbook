# Check an existing judge export

Use a JSONL file with the original input, the answer, a stable input ID, a distinct execution ID for each attempt and one judgment per execution. You can compare an exported judgment with your own decision without running the judge again.

## Try a Promptfoo-style file

In **Import**, choose [verdicts.jsonl](../examples/quickstart/verdicts.jsonl) and a development source. Use this fictional template and expand **External judge**.

```json
{"id":"sample","vars":{"case_id":"sample","question":"Question"},"response":{"output":"Answer"},"gradingResult":{"pass":true},"grader":"sample","grader_error":null,"success":true}
```

| Faultbook field | JSON Pointer | Meaning |
| --- | --- | --- |
| Input | `/vars/question` | Full request, including any context needed to review it |
| Input ID | `/vars/case_id` | Stable across attempts |
| Execution ID | `/id` | Distinct attempt |
| Actual response | `/response/output` | Answer shown during review |
| External verdict | `/gradingResult/pass` | Whether the whole answer passed |
| Grader error | `/grader_error` | Optional failure of the check itself |
| Grader version | `/grader` | Optional nonempty Unicode string, up to 256 characters |

The IDs, question, version and error paths in this example are choices for this file. Check your actual export. [Promptfoo’s format guide](https://www.promptfoo.dev/docs/configuration/outputs/#jsonl-format) says to “treat missing grades as ungraded.” A false `success` flag alone cannot tell you whether a judge failed an answer. If you have only a test index, join the original input and stable IDs to the export before importing. If any value is missing from the source, recover it from your own records.

A verdict can be a boolean or the text Pass or Fail, ignoring case. Use one type per mapping. A null or absent grade, including a null `gradingResult`, stays ungraded. A grader error takes precedence over a verdict. Leave the error absent, null, false or empty when the grader ran successfully. Use **Execution error** separately when the agent itself failed.

## Reveal and compare

1. Confirm the response field, validate and save the file. Map grading fields separately from every field you show or share. Never put a grade in Reference.
2. In **Review**, label each outcome and any active failure modes. Finish all related attempts, including those from other imports. Defer and Unreviewed keep the results hidden.
3. In **Verdicts**, choose **Reveal verdicts**. The sample has two graded executions, one ungraded answer and one grader error. A miss means the grader passed an answer you failed. A false alarm means it failed an answer you passed.

Each reveal preserves the first labels for that batch. New attempts require review. Later changes to the labels for an input exclude its related attempts from the current counts. The table still shows the original review. Test and audit inputs stay hidden.

If two files from the same source reuse an execution ID and disagree, resolve the conflict in **Review evidence**. Faultbook counts a grade only if its file contains the input ID, question and outcome you reviewed. Other grades stay visible as **Excluded**. Two graders can still score the same answer when all three fields match.

Each version gets separate counts. Keep different unversioned graders in different files. Counts describe the executions in this batch, which can include several attempts at the same question. They cannot establish accuracy on unseen inputs.

If a version contains an unpaired Unicode surrogate, validation rejects the file and identifies the line and field. Correct the version in the source export before trying again. Older projects keep these entries under **Invalid Unicode** with the original JSON spelling, separate from valid versions.
