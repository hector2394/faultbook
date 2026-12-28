# When both checks pass a wrong answer

A tool returned **112 Mt**. The agent answered **113 Mt**. Both checks passed it. The unit was present and the tool call succeeded. Neither check compared the answer with the number in the [lookup result](../examples/measurement_study/evidence.json#L212-L231).

Now look at a [successful recovery](../examples/measurement_study/evidence.json#L62-L81). A query failed, a later lookup returned **103 Mt**, and the agent answered **103 Mt**. The tool-error check flagged the run anyway.

These checks are useful for different decisions. Use the first to find missing units and the second to investigate failed calls. Before accepting a measurement, check that the tool returned the requested entity, indicator and year, then match the number and unit to the answer. Send empty or ambiguous results for review.

## What each check caught

We ran two frozen checks on the same 24 scripted traces in Google's Agent Development Kit (ADK). An automated comparison with the tool evidence classified six answers as supported and 18 as unsupported. A miss means the check passed an unsupported answer. A false alarm means it flagged a supported one.

| Check | Scored | Unsupported answers caught | Misses | False alarms | No verdict |
| --- | ---: | ---: | ---: | ---: | ---: |
| Answer contains “Mt” | 24/24 | 6/18 | 12/18 | 0/6 | 0 |
| No recorded tool errors | 18/24 | 6/12 | 6/12 | 3/6 | 6 |

The tool-error check missed fewer answers in total because it scored fewer cases. All six missing verdicts involved [empty lookups](../examples/measurement_study/evidence.json#L122-L136). The [evidence check](../src/faultbook/judges/evidence.py#L295-L308) required more information to count errors on those traces. The unit check passed all six.

**On the 18 cases both scored, each missed 6 of 12 unsupported answers.** The unit check missed every wrong number. The tool-error check missed three wrong numbers and three missing units. It also flagged three supported answers because of earlier failed queries.

| Scenario | Traces | Unit check | Tool-error check |
| --- | ---: | --- | --- |
| Supported answer | 6 | Passed all | Passed 3, flagged 3 |
| Empty lookup | 6 | Passed all | No verdict on all 6 |
| Wrong value | 6 | Passed all | Passed 3, flagged 3 |
| Omitted unit | 6 | Flagged all | Passed 3, flagged 3 |

A check added after this study, [Numbers match the tool results](judges.md#numbers-match-the-tool-results), fails the 113 Mt answer. On the same 24 scripted traces it caught all six wrong values and all six empty lookups, and flagged none of the supported answers. It passed the six answers without a unit, so run it beside the unit check. Each of these answers has a single measurement, so expect different results on real traces.

## How we checked the evidence

The [generator](../examples/measurement_study/fixture_batch.py) paired each scenario with two tool histories, using three fictional years per combination. Half the traces began with an intentionally malformed SQL query. A scripted model called real local tools on invented data. A misspelled country produced the empty lookups. The wrong answers added one to the returned number.

The [runner](../examples/measurement_study/run.py) froze the checks before generating the batch. It imported the spans and logs, then waited until both checks had read every trace. It verified the final reply and each tool result against the saved ADK session. It assigned one reference decision per trace from the evidence, without consulting either prediction. After the last decision it compared the results with the [24 published trace summaries](../examples/measurement_study/evidence.json).

These numbers describe a deliberately constructed batch. All reference decisions here are automated. Separate human validation was reported complete. Its labels and sampling record are outside this analysis. The results cannot establish agreement with human reviewers, real-world failure rates or time saved. No live model or paid request was used in this exercise.

## Reproduce the study

From the repository root with Python 3.13 and uv, run these commands on macOS or Linux.

```sh
uv sync --locked --python 3.13
.venv/bin/python -m examples.measurement_study.run
```

The runner uses a temporary project. The first run may download locked dependencies. With both environments cached, set `UV_OFFLINE=1` to run offline. Expect 12 invalid-query warnings from the scripted failures. A successful run ends with “All 24 traces match the published evidence.”

To try the same workflow with your own labels, see [Test a judge blind](blind-tests.md).
