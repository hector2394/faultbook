# Which answer has evidence?

Both runs report 42 MWh. The judge passes both because the number and unit match the expected answer. The reviewer fails one. The rule requires a tool result that supports the answer.

[Watch the 30-second walkthrough](../assets/review.mp4) or [start the static sample](../frontend/README.md#run-locally). The traces, reviews and test results are fictional.

## Check the second call

1. Open **Unsupported answer** and choose **Review trace**. In `dev-042`, the first query asks for a column that does not exist. The second runs successfully but returns `[]`. The agent gives an answer anyway.
2. Choose **Compare other run**. In `dev-043`, the retry uses the full site name, Beacon Solar. It returns a row with value `42` and unit `MWh`. The reviewer passes this answer.
3. Switch to **Tool error**. The first call still counts as a tool error even though the agent recovered. Track that separately from whether the answer has evidence.

A check for the text `MWh` would accept both answers. A check for a failed call would flag both. Neither can tell you which retry found the reading.

## Read the separate test

Return to **Unsupported answer** and open **Judge report**, then **Verdict breakdown**. The two runs above share one question and belong to development. Neither appears in the 100 reserved inputs.

| What happened | How to read it |
| --- | --- |
| 4 misses in 20 human failures | The judge passed 20% of the failures it could score. |
| 3 false alarms in 76 human passes | It flagged 3.9% of the passes it could score. |
| 4 failed verdicts | Three replies were empty and one was invalid. All four followed failed lookups. |

The error rates describe 96 pairs. The four missing decisions came from the very cases where evidence can be hard to find. Keep reviewing those cases by hand. Investigate the omissions on development runs before [testing a revised judge on fresh inputs](blind-tests.md).

## Repeat the review locally

The [package quickstart](../README.md#run-locally) uses a meter agent with the same retry pattern. Follow the tool results to label its two runs. The installed read-only example uses a separate inventory question. Its numbers belong to that example alone.

The [scripted ADK test](../examples/adk-case-study/tests/test_main.py) shows how a failed SQL query and a later lookup appear in an exported trace. The [tool tests](../examples/adk-case-study/tests/agent/test_tools.py) show why an empty result needs a separate check. Run the [isolated ADK suite](development.md#adk-example) to reproduce them offline. Scripted replies can verify trace handling, but they cannot measure a live model's accuracy.
