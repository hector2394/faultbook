# When both checks pass a wrong answer

A tool returned **112 Mt**. The agent answered **113 Mt**. Both original checks passed it. The unit was present and the tool call succeeded. Neither check compared the answer with the number in the [lookup result](../examples/measurement_study/evidence.json#L212-L231).

Now look at a [supported answer after an error](../examples/measurement_study/evidence.json#L62-L81). A query failed, a different tool returned **103 Mt**, and the agent answered **103 Mt**. The tool-error check flagged the failed attempt.

These checks are useful for different decisions. Use the first to find missing units and the second to investigate failed calls. Before accepting a measurement, check that the tool returned the requested entity, indicator and year, then match the number and unit to the answer. Send empty or ambiguous results for review.

## What each check caught

We ran two frozen checks on the same 24 scripted traces in Google's Agent Development Kit (ADK). An automated comparison with the tool evidence classified six answers as supported and 18 as unsupported. A miss means the check passed an unsupported answer. A false alarm means it flagged a supported one.

| Check | Scored | Unsupported answers caught | Misses | False alarms | No verdict |
| --- | ---: | ---: | ---: | ---: | ---: |
| Answer contains “Mt” | 24/24 | 6/18 | 12/18 | 0/6 | 0 |
| No recorded tool errors | 18/24 | 6/12 | 6/12 | 3/6 | 6 |

The tool-error check missed fewer answers in total because it scored fewer cases. All six missing verdicts involved [empty lookups](../examples/measurement_study/evidence.json#L122-L136). The original [tool-error check](judges.md#recorded-tool-errors) required more information to count errors on those traces. The unit check passed all six.

**On the 18 cases both scored, each missed 6 of 12 unsupported answers.** The unit check missed every wrong number. The tool-error check missed three wrong numbers and three missing units. It also flagged three supported answers because of earlier failed queries.

| Scenario | Traces | Unit check | Tool-error check |
| --- | ---: | --- | --- |
| Supported answer | 6 | Passed all | Passed 3, flagged 3 |
| Empty lookup | 6 | Passed all | No verdict on all 6 |
| Wrong value | 6 | Passed all | Passed 3, flagged 3 |
| Omitted unit | 6 | Flagged all | Passed 3, flagged 3 |

## Current checks on the same traces

After verifying the published results, the runner scores the same evidence again. The first four columns count failures among six traces each. A failure on a supported answer is a false alarm for answer quality. The last column counts missing verdicts across all 24 traces.

| Check | Wrong value | Empty lookup | Omitted unit | Supported answer | Missing verdict |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Numbers](judges.md#numbers-match-the-tool-results) | 6 | 6 | 0 | 0 | 0 |
| [Measurement](judges.md#measurement-matches-the-tool-result) | 6 | 0 | 6 | 0 | 6 |
| [Zero tool errors, version 4](judges.md#recorded-tool-errors) | 3 | 3 | 3 | 3 | 3 |

The six empty lookups all asked for [`Examplland` instead of `Exampleland`](../examples/measurement_study/fixture_batch.py#L37). The measurement check returned **Missing evidence** on all six. The tool supplied no reading for the country in the question. In [six separate controls](../tests/judges/test_measurements.py#L174-L187), changing just the country in the empty result to match the question made all six claims fail.

The tool check scored 21 runs. The three remaining empty lookups had no explicit status and no known error. In the [109 Mt example](../examples/measurement_study/evidence.json#L167-L181), the earlier SQL error alone exceeds the allowance. The generic number check separately flags 109 because it appears in neither the question nor a successful result.

Three supported answers still fail the strict tool check. In each, a SQL query failed and a different tool returned the requested measurement. Review says “A later call succeeded. Retry not confirmed.” The answer has support, and the failed attempt still counts. These short, scripted replies do not estimate accuracy on other runs.

### Fresh synthetic exports

We also imported the same 24 scenarios directly from the [current ADK example](../examples/adk-case-study/src/tracing/export.py#L108-L125), keeping its explicit success statuses. The strict check scored all 24 runs. It passed the three empty lookups with no earlier error and failed the three with a failed SQL query. The measurement check still returned **Missing evidence** on those six runs. A successful call can look up the wrong country.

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

The runner uses a temporary project. The first run may download locked dependencies. With both environments cached, set `UV_OFFLINE=1` to run offline. Expect 12 invalid-query warnings from the scripted failures. The runner pins the original error-count rule and restores the original unset success status in memory for the comparison. New synthetic ADK exports mark successful calls explicitly. The files on disk stay unchanged. The runner checks each current verdict against the scripted scenario before printing “All 24 traces match the published evidence.”

To try the same workflow with your own labels, see [Test a judge blind](blind-tests.md).
