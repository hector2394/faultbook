# Statistics

The `faultbook.stats` package compares a judge with human labels offline. [Blind tests](blind-tests.md) use its error rates and intervals. The corrected failure rate described below is not in the app.

## Read the results

A failure is positive. Sensitivity is the share of human failures caught. Specificity is the share of human passes cleared. The [scoring code](../src/faultbook/stats/scoring.py) counts misses over paired human failures and false alarms over paired human passes. It reports deferred and missing human labels separately from missing or failed judge calls. The raw flag rate uses all valid judge calls, including those without a human label.

Choose one execution per input before scoring. Repeated inputs are rejected. Only independent, complete calibration samples support error-limit decisions. A two-sided 95% exact interval meets a limit when its upper endpoint is at or below it. A lower endpoint strictly above the limit exceeds it. All other cases are inconclusive.

A random sample of human labels gets a 95% Wilson interval. A fully reviewed batch gets its observed fraction. Challenge cases and samples balanced by outcome cannot estimate prevalence directly. See the [binomial interval formulas](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm).

## Reproduce the experiment

```sh
uv run --offline --locked python -m experiments
```

Use CPython 3.13 to reproduce the simulation. The [experiment](../experiments/simulation.py) uses seed 8821. The balanced study draws 40 human failures and 40 passes for calibration, then 100 independent target predictions. The baseline has 90% sensitivity, 95% specificity and 10% prevalence.

The reference uses [Figure 10 and equations 7 to 12](https://arxiv.org/html/2511.21140v4#S4.SS2). The paper says the unbiasedness result “relies on the invariance of the judge behavior between the test and calibration distributions”. The [independent check](../tests/stats/test_adjustment.py) uses decimal arithmetic and expresses the calculation in terms of true and false positive rates.

Coverage is the share of returned intervals that contain the true failure rate. The reference column requires both classes, an observed J (sensitivity plus specificity minus one) of at least 0.05 and a positive adjusted denominator. The numerical checks also require the two exact lower endpoints to sum to more than one and the unrounded corrected fraction to lie in [0, 1].

| Balanced study, exact binomial weights | Reference withheld | Reference coverage | Withheld after checks | Coverage after checks |
| --- | ---: | ---: | ---: | ---: |
| Baseline | <0.01% | 97.02% | 4.01% | 98.49% |
| 1% prevalence | <0.01% | 98.20% | 37.41% | 98.46% |
| 55% sensitivity and specificity | 28.64% | 96.67% | 98.43% | 67.09% |
| Target specificity falls to 90% | <0.01% | 89.17% | 0.72% | 89.21% |

The weak judge passes the numerical checks mainly when calibration happens to look unusually good. In 250,000 simulated trials, the rule returned 3,952 intervals and 2,666 covered the true rate. With the specificity shift, the rule returned almost every interval and still fell short of 95% coverage.

**The correction stays provisional.** Sample size matters. With just three target predictions, the baseline checks return an interval in 43.35% of trials. Coverage among those intervals drops from 98.49% to 90.02%, below a 95% target.

Before validation, freeze the scenarios, thresholds and sample sizes. The balanced example uses `plan = StudyPlan(requirements, calibration_size=80, target_size=100, fixed_failures=40)`. That fixes the calibration sample at 40 human failures and 40 human passes. Omit `fixed_failures` for random calibration, where the class split can vary.

Record the plan that produced each result with `Evidence(..., plan=plan)` or `Evidence.simulated(..., plan=plan)`. Keep the original plan and pass it alongside the completed study to [`report(..., study=study, plan=plan)`](../src/faultbook/stats/reporting.py). If any required evidence is missing, the plans differ or the samples do not match, the report keeps the raw rate and explains why it withheld the correction. Older calls without sample sizes or evidence plans also keep the raw rate.

The report also withholds corrections when validation is stale, inputs overlap, calibration labels or predictions are missing, or error rates cannot transfer. For simulations, specify the minimum returns and maximum standard error in advance. The current conservative rule uses the worst-case standard error and the lower endpoint of a 95% exact coverage interval. These examples establish no universal threshold. If the weak judge or the shift is plausible and the target is 95%, the report withholds every correction.

## Equal human effort

With 80 random human labels at 10% prevalence, the human-only interval averages 13.16 percentage points wide. The following reference results use the same label budget and 50,000 trials per scenario, restarting the seed each time. Draws proceed in order of human failures, caught failures, cleared passes and target flags. Mean widths use returned intervals only.

| Target predictions | Withheld | Coverage | Mean width in points |
| --- | ---: | ---: | ---: |
| 100, baseline | 0.056% | 94.47% | 22.30 |
| 1,000, baseline | 0.046% | 95.13% | 15.50 |
| 1,000, target specificity falls to 90% | 0.046% | 61.48% | 18.46 |
| 1,000, 97% sensitivity and 99% specificity on both samples | 0.020% | 98.95% | 10.28 |

## Why resampling only the labels falls short

Resampling just the calibration pairs holds the target flag rate fixed (Ch5, Python Code for Estimating Success Rates). In 25,000 balanced trials with 5,000 resamples per distinct calibration result, that interval covered 73.34% and averaged 11.24 points wide. The two-sample reference covered 97.02% and averaged 19.42 points wide. Fixing the batch at exactly ten failures changed bootstrap coverage to 81.55%.

Replaying those same trials with exact bootstrap cutoffs gives 73.60% and 81.69%. [Summing over all possible samples](../experiments/bootstrap.py) gives 73.71% and 81.61%. The first difference comes from finite resampling, the second from which trials were drawn.

The simulation uses separate streams derived from the seed for resampling and the fixed batch. It prints standard errors for withholding, conditional coverage and width. Bootstrap standard errors condition on the cached resamples and omit variation from drawing a new cache.
