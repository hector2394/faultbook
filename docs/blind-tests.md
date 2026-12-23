# Test a judge blind

A blind test shows how often a frozen judge is wrong. You label inputs that nobody has seen, without knowing what the judge said about them. faultbook then compares the two.

## Before you start

- Freeze a judge in **Judges**, and freeze it again if your development runs have changed. See [Run local checks](judges.md).
- Import the inputs as **Reserved test**. Each needs an input ID, or its full input, so that reruns of the same question stay together. faultbook tests one run per input, the first one you imported.
- Set inputs aside for each failure mode. An input can be used in one blind test only.
- Decide how many inputs you need. Even a judge with no errors needs 17 real failures to meet a 20% miss limit, and 36 to meet a 10% limit. False alarms need the same number of passes.

## Run the test

Open **Review**, then **Blind tests**.

1. Say which inputs the result should describe and how you chose them. Confirm a random draw only if you made one. Inputs imported as challenge cases rule it out. So does a reserved input that cannot be tested, because its evidence conflicts or it has neither an input ID nor a full input. The page counts those, and they affect only the next test you finish. If you import the missing details later, the input can be tested.
2. Set the highest miss rate and false alarm rate you would accept. A miss is a failure the judge passed. A false alarm is a pass it flagged.
3. Choose **Start blind test**. This saves the plan, then the judge reads every input before you see any of them. Its results stay hidden. If the server restarts while the judge is reading, choose **Continue reading**. With a [paid judge](paid-judge.md), the button is **See the cost** and nothing is sent until you approve it.
4. Label each input **Present**, **Absent** or **Defer**, then choose **Save final label**. You cannot change a label, skip an input or go back. You can stop and continue later.

The report appears after the last label. It shows totals only and never says which inputs the judge got wrong. Those inputs are then used up, because a judge tuned on them would no longer be tested on anything new.

## Read the report

| Result | What it means |
|---|---|
| Meets limit | The whole 95% interval is at or below your limit. |
| Exceeds limit | The whole 95% interval is above your limit. |
| Inconclusive | The interval crosses your limit. Test more inputs to find out. |

The report shows rates without intervals or a conclusion when you did not confirm a random draw, deferred an input, or the judge could not check one. It also compares the judge with two checks that ignore the evidence, one that always flags and one that always clears.

A result stops applying when the failure mode's rule changes, new evidence arrives for a tested input, or an import shows that a tested input is the same question as a run you saw elsewhere. An unfinished test ends for the same reasons. Inputs you had not opened can then join a new test.

[Statistics](statistics.md) explains the intervals. To see a finished report on fictional data, run `faultbook ui --read-only` and open **Judge report**.
