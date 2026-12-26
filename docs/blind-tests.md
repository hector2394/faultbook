# Test a judge blind

A blind test shows how often a frozen judge is wrong. You label inputs that nobody has seen, without knowing what the judge said about them. You can test two judges together. Both read the same inputs and you label each input once.

## Before you start

- Freeze a judge in **Judges**, and freeze it again if your development runs have changed. See [Run local checks](judges.md).
- Import the inputs as **Reserved test**. Each needs an input ID, or its full input, so that reruns of the same question stay together. faultbook tests one run per input, the first one you imported.
- Set inputs aside for each failure mode. An input can be used in one blind test only.
- Enter your miss and false alarm limits to see the smallest sample that could meet both, even with zero errors. The calculation uses the [same two-sided exact interval](statistics.md) as the report. It reads no reserved labels.

At 5% for both limits, the judge needs at least 72 failures and 72 passes. A batch of 100 cannot meet both limits. With 144 inputs you could still have too few failures. A 0% limit cannot be established with a finite sample. You can proceed for descriptive results, but this consumes the inputs. Plan the draw before looking at any labels.

## Run the test

Open **Review**, then **Blind tests**. To compare two judges, use **Compare with** to pick an earlier version. Both versions must be frozen on the same development runs for the current rule and use different settings. Freeze the first version before saving the second.

Check the fields and destination for each judge. You can compare models on different services. The app shows both estimates and reserves the combined maximum before sending either request. A model configured as free still needs your approval. If the app stops after sending a request, the report includes its recorded cost, or the approved maximum if the outcome is unknown. A retry needs fresh approval and may cost extra.

1. Say which inputs the result should describe and how you chose them. Confirm a random draw only if you made one. Inputs imported as challenge cases rule it out. So does a reserved input that cannot be tested, because its evidence conflicts or it has neither an input ID nor a full input. The page counts those, and they affect only the next test you finish. If you import the missing details later, the input can be tested.
2. Set the highest miss rate and false alarm rate you would accept. A miss is a failure the judge passed. A false alarm is a pass it flagged.
3. Choose **Start blind test**. This saves the plan, then each judge reads every input before you see any of them. Results stay hidden. If the server restarts while the judge is reading, choose **Continue reading**. With a [model judge](paid-judge.md), the button is **See the cost** and nothing is sent until you approve it.
4. On a narrow screen, use **Jump to decision** and **Back to evidence** to switch panels. Label the input **Present**, **Absent** or **Defer**, then choose **Save final label**. Once you see **Label saved**, your decision is final even if the next input takes time to load. Focus moves to that input or, after the last label, to the report. You can stop and continue later. You cannot skip an input or go back.

If the connection drops before you get confirmation, choose **Retry loading blind tests**. This checks progress without starting a test or submitting another label. If the test never started, the plan stays on this page so you can try again. A model judge needs fresh approval.

After the last label, each judge gets a separate report. If one judge could not check an input, that affects only its own results. Check the number of valid examples before comparing rates. Each report shows totals only and never says which inputs the judge got wrong. Those inputs are then used up, because a judge tuned on them would no longer be tested on anything new.

## Shared cases

With two judges, **Shared cases** shows how many inputs both scored, only one scored or neither scored. The second row breaks out the inputs you deferred. A check error or missing evidence never counts as a pass.

For misses, **Both** counts failures both judges passed. **Neither** counts failures both caught. For false alarms, the same columns count passes both flagged or both cleared. Each error row uses only inputs that have both verdicts and a definite human label. A dash means the class is absent. If the judges never scored the same inputs, there is no shared comparison.

In the [scripted study](case-study.md), the judges scored 24 and 18 inputs. Both missed six of the twelve unsupported answers they scored together, but only three misses were the same. The six cases one judge skipped still matter. Use the full reports to check your limits.

## Read the report

| Result | What it means |
|---|---|
| Meets limit | The whole 95% interval is at or below your limit. |
| Exceeds limit | The whole 95% interval is above your limit. |
| Inconclusive | The interval crosses your limit. Test more inputs to find out. |

The report shows rates without intervals or a conclusion when you did not confirm a random draw, deferred an input, or the judge could not check one. It also compares the judge with two checks that ignore the evidence, one that always flags and one that always clears.

A result stops applying when the failure mode's rule changes, new evidence arrives for a tested input, or an import shows that a tested input is the same question as a run you saw elsewhere. An unfinished test ends for the same reasons. Inputs you had not opened can then join a new test.

[Statistics](statistics.md) explains the intervals. To see a finished report on fictional data, run `faultbook ui --read-only` and open **Judge report**.
