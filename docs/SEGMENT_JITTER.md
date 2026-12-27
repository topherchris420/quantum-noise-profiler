# Can wider intervals earn their width?

Exploratory synthetic comparison, 2026-12-27. Base [v0.3.0](https://github.com/topherchris420/quantum-noise-profiler/commit/c133a2d5f7e25de25b7e5af2ef05ef1d73930890).
This research module never issues or suppresses a QNP warning.

## The observation that motivated the experiment

[Experiment P](../results/V03_SUMMARY.md) failed P.C1. Six of ten simultaneous readout series
rejected a constant rate against a limit of one. The [December 13 analysis](CHANGEPOINT_REANALYSIS.md)
used that same pilot after inspection. It missed 17/110 next counts at nominal 90% coverage.
Fourteen misses had instability below 0.02. Keeping scores at most 0.1 retained 78 forecasts,
including 14 misses. A low probability of a recent change can coexist with substantial variation
around a stable mean. These dependent forecasts do not identify the cause or provide a fresh test.
No candidate was fitted or evaluated on those records.

## Model and checks

[The candidate](../src/qnp/segment_jitter.py) draws a mean and concentration at each reset.
With hazard 0.1 a gap starts a new independent segment. Otherwise the pair persists.
For each batch draw a fresh rate from Beta(μϕ, (1−μ)ϕ) and then draw a binomial error count.
Integrating out the batch rate multiplies conditional binomial variance by (n+ϕ)/(1+ϕ).
The prior puts half its mass on a fixed binomial rate and 1/8 each at ϕ = 250, 1,000, 4,000,
16,000. The mean takes 1,024 equally weighted values sin²((j+½)π/(2×1,024)), starting at j=0.
These are modeling choices, not device estimates.

For each state and start index, multiply the previous joint posterior by (1−h) and the new
count likelihood. Add a new start with mass h times the state prior and likelihood (mass one
before the first observation). Normalize and accumulate log normalizers including the likelihood
scaling offsets. A reverse pass sums the reset and continuation contributions for smoothed
boundaries. Monitoring uses filtered values only. For T batches and G states, retaining starts
takes O(T²G) time, with O(TG) working memory for the filter plus bounded likelihood caches.
Prediction sums the full state mixture in count blocks until both quantiles are reached.

The recursion is exact for this **finite prior** up to floating-point arithmetic. The mean grid
approximates continuous Jeffreys integration. [Independent tests](../tests/test_segment_jitter.py)
enumerate every partition, up to 2,048, using SciPy distribution PMFs and three hazards. They
compare log evidence, each boundary, the final start distribution, every small-support predictive
mass, mean, endpoints and instability. Doubling the mean grid changed 0/528 development intervals
and changed the mean by at most 5.50e-10 errors. This checks local resolution only. Neither the
concentration choices nor the hazard have been shown to generalize.

## Matched design

[Runner](../tools/segment_study.py) and [scoring checks](../tests/test_segment_study.py).
Independent PCG64 streams use seed lists [split root, regime index in table order, session index].
Development used 8 sessions per regime (894170031). Calibration used 399 sessions per null
(581239744). Evaluation used 240 sessions per regime (752318692). Settings were fixed locally
before evaluation. There was no external preregistration. These evaluation streams are now spent.

Each session has 12 batches of 4,000 shots starting at 2%. Jitter uses independent beta draws with
concentration 1,500, between fitted grid values. Changes start in batch 7 and last through batch 12.
The full step raises the mean to 3%, the small step to 2.2%. The correlated stress case starts with
a random sign, switches sign with probability 0.15 each batch, and offsets 2% by ±0.4 percentage
point. It has no injected degradation, though it can look like persistent changes.

Both methods see identical histories and forecast batches 2–12. The comparator is the actual
[released change forecaster](../src/qnp/changepoint.py), not the production drift channel.
Both assume no new change at the forecasted batch and use inclusive central 90% count intervals.
All 11 forecasts count. The primary contrast is the mean interval score difference on jitter.
[Interval score](https://search.r-project.org/CRAN/refmans/scoringutils/html/interval_score.html)
is width (upper minus lower) plus 20 times the distance outside the interval. Smaller is better.
Differences are candidate minus released. Approximate 95% Monte Carlo limits use the standard
error of paired session means times 1.96. They describe simulation variation at fixed settings,
without multiplicity correction or calibration uncertainty.

## Results on independent synthetic sessions

Each pair reads released / candidate, with 2,640 predictions per method per row.
Widths and scores are in error counts. The score change column gives paired 95% limits.

| Regime | Misses | Coverage (%) | Width | Score | Score change [95%] |
|---|---:|---:|---:|---:|---:|
| Steady | 229 / 122 | 91.3 / 95.4 | 33.0 / 40.1 | 40.9 / 44.1 | +3.25 [2.79, 3.70] |
| Jitter | 946 / 345 | 64.2 / 86.9 | 35.9 / 62.0 | 121.7 / 87.8 | −33.88 [−38.92, −28.85] |
| Change | 521 / 388 | 80.3 / 85.3 | 38.9 / 54.4 | 96.4 / 102.2 | +5.73 [4.77, 6.69] |
| Mixed | 1,156 / 515 | 56.2 / 80.5 | 41.0 / 78.2 | 196.0 / 142.9 | −53.07 [−59.86, −46.29] |
| Small mixed | 1,020 / 391 | 61.4 / 85.2 | 37.0 / 63.2 | 128.5 / 91.4 | −37.08 [−41.92, −32.24] |
| Correlated | 637 / 327 | 75.9 / 87.6 | 35.3 / 54.4 | 93.8 / 83.1 | −10.70 [−13.69, −7.71] |

On jitter the coverage gain was 22.8 percentage points [20.7, 24.8], with 26.2 additional
counts of width [24.3, 28.0]. Candidate coverage was 86.9% [86.0, 87.8]. Extra width paid
for itself under jitter and hurt on steady and clean-step series. Discrete central intervals
can exceed nominal coverage. No single design here establishes calibration.

| Shift | Batch 7 coverage (%) | Batches 8–12 coverage (%) |
|---|---:|---:|
| Change | 2.5 / 4.2 | 85.4 / 90.1 |
| Mixed | 15.4 / 42.9 | 56.6 / 84.8 |
| Small mixed | 61.3 / 90.0 | 60.4 / 85.8 |

The clean step caught both methods by surprise. The hazard enters inference about earlier
gaps only. On jitter, among 1,712 forecasts **both** scored at most 0.1, misses were
589 / 254. The candidate alone retained 2,081 and missed 265. Even below 0.02 it missed
238/1,733. Instability measures whether the current segment is under three batches old.
It is a poor substitute for an error probability. No abstention certificate was sought.

## Warning stress test

Compare two online latest-gap reset probabilities (released model R and candidate S) with a
separate upward binomial CUSUM C. C uses the first three batches' Jeffreys pooled mean and a
+1 percentage point alternative, adding the log likelihood ratio with a floor at zero. All
methods monitor batches 4–12. C knows the full step size and direction, while R and S allow
changes in either direction. Neither reset statistic is a production v0.3 warning.

For each method and null, strictly exceed the 380th of 399 independent calibration session
maxima (ascending). This targets a 5% chance of any crossing under exchangeability, subject
to ties. Steady calibrates clean changes, jitter calibrates both mixed cases. Transfer the
jitter cutoffs unchanged to correlated sessions. Selecting a null in advance is an advantage
that may be unavailable in practice. Evaluation rates differ, so this is a matched **target**
comparison with no retuning to equalize observed rates.

| Null | R false alerts [Wilson 95%] | S false alerts [Wilson 95%] | C false alerts [Wilson 95%] |
|---|---:|---:|---:|
| Steady | 9 [2.0–7.0%] | 12 [2.9–8.5%] | 18 [4.8–11.5%] |
| Jitter | 15 [3.8–10.1%] | 9 [2.0–7.0%] | 11 [2.6–8.0%] |
| Correlated | 6 [1.2–5.3%] | 26 [7.5–15.4%] | 44 [14.0–23.7%] |

Counts are per 240 sessions. Below, each triple reads R / S / C. Only the first crossing
counts. An early crossing or silence fails detection. Delay is in batches, zero at onset.
The last column assigns six to each failure to expose selection by successful detection.

| Shift | Early | Detected | Silent | Mean delay on hits | Mean with penalty |
|---|---:|---:|---:|---:|---:|
| Change | 2 / 3 / 5 | 215 / 217 / 235 | 23 / 20 / 0 | 0.13 / 0.13 / 0.16 | 0.74 / 0.70 / 0.28 |
| Mixed | 4 / 0 / 4 | 55 / 26 / 206 | 181 / 214 / 30 | 0.36 / 0.15 / 1.67 | 4.71 / 5.37 / 2.28 |
| Small mixed | 2 / 2 / 3 | 3 / 3 / 27 | 235 / 235 / 210 | 3.67 / 3.00 / 2.85 | 5.97 / 5.96 / 5.65 |

The candidate can explain away persistent shifts as fluctuations. Its short conditional
delay in mixed sessions excludes 214 failures. All three struggle with the small shift.

## Implications for [P04](../experiments/P04_FOLLOWUP_PLAN.md)

- **H1.** Keep the segment model as a forecast comparator. Its benefit depends on the
  generator. Synthetic jitter resembles its likelihood, and serial dependence remains
  unmodeled. A correlated generator does not supply the missing correlated forecaster.
- **H2.** Keep CUSUM and existing warnings. The mixed results argue against gating alerts
  with this score. A complete study still needs both frozen v0.3 drift policies, a temporal
  model, matched session budgets, independent labels and prespecified effect and delay rules.
  No supermartingale proof, anytime validity or hardware sensitivity follows.
- **H3.** Untested. Nothing here estimates remapping value, resource costs or failed jobs.

Only one horizon, baseline mean, shot count, step time, direction and two step sizes were
studied. No missing batches, shared device effects or changing calibration schedules were
modeled. Use fresh streams for revisions. Device conclusions require a locked protocol,
separate permissions and spending authorization, and independent held-out sessions across
devices and calibration cycles. The historical pilot remains development evidence.

## Reproduce locally

From the repository root with QNP installed in editable mode and pytest available, run

```sh
python -m pytest -q tests/test_changepoint.py tests/test_segment_jitter.py tests/test_segment_study.py
python tools/changepoint_reanalysis.py --check
python tools/segment_study.py --evaluation > synthetic-replay.json
```

Without the evaluation flag the runner uses development sessions. JSON includes thresholds,
session counts, uncertainty, subset denominators and the development grid check.
The recorded comparison used Python 3.12.16, NumPy 2.3.5, SciPy 1.17.0 on Linux.
Random variate algorithms and floating-point details may differ across environments.
