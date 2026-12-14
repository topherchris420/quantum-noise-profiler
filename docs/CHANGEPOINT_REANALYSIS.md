# Steady, jittery, or changed? A reanalysis of the IBM Fez readout series

**Status: exploratory development analysis (2026-12-13).** These are the same twelve batches that
Experiment P recorded and that `tools/pilot_diagnostics.py` already described. Nothing here is a
confirmatory test, and the registered P.C1 outcome (failed, 6 of 10 series reject a constant rate) is
unchanged. The model and its settings were chosen after the data were seen; they are candidates for the
independent follow-up in [P04](../experiments/P04_FOLLOWUP_PLAN.md), which already names a
beta-binomial and a temporally structured alternative as comparators.

## Why this matters

P.C1 said the constant-rate model is wrong. It did not say what is right, and a monitor needs to know:

- **Jitter** (the rate wobbles from batch to batch around a stable mean, with no memory) means the monitor
  should widen its noise model and stay quiet.
- **Change** (the rate holds, moves, then holds again) means the monitor should locate the move and
  forecast from the new level.

[`src/qnp/changepoint.py`](../src/qnp/changepoint.py) compares three models of each series by exact
marginal likelihood: one constant rate, beta-binomial jitter, and a product-partition change model whose
evidence is summed over all 2,048 segmentations of twelve batches. Equal prior odds; the module names a
model only at posterior probability 0.95 or more and otherwise reports **undetermined**. It is standard
library only and submits no jobs.

## Result

`python tools/changepoint_reanalysis.py` verifies the recorded run entry against
`results/MANIFEST.sha256`, rebuilds the counts, and writes
[`docs/evidence/changepoint-fez.json`](evidence/changepoint-fez.json). Change prior 0.1 per boundary.

| Series | Registered G-test p | Constant | Jitter | Change | Reading |
|---|---|---|---|---|---|
| `108:p(0\|1)` | 2.7e-24 | 0.00 | 0.02 | **0.98** | change after batches 5 and 7 |
| `108:p(1\|0)` | 0.00016 | 0.02 | 0.93 | 0.05 | undetermined, leans jitter |
| `127:p(0\|1)` | 0.00014 | 0.01 | 0.87 | 0.12 | undetermined, leans jitter |
| `127:p(1\|0)` | 0.84 | 0.73 | 0.26 | 0.00 | undetermined |
| `54:p(0\|1)` | 0.0052 | 0.19 | 0.80 | 0.00 | undetermined, leans jitter |
| `54:p(1\|0)` | 0.43 | 0.67 | 0.30 | 0.03 | undetermined |
| `59:p(0\|1)` | 0.038 | 0.50 | 0.48 | 0.03 | undetermined |
| `59:p(1\|0)` | 0.0084 | 0.12 | 0.47 | 0.42 | undetermined, jitter or change |
| `87:p(0\|1)` | 0.98 | 0.75 | 0.24 | 0.01 | undetermined |
| `87:p(1\|0)` | 0.00051 | 0.02 | 0.58 | 0.40 | undetermined, jitter or change |

Of the six series that rejected a constant rate, one shows a decisive change episode, three lean toward
memoryless jitter, and two cannot be told apart in twelve batches. The one change is the qubit-108
excursion the README already describes: about 0.96% for batches 0 to 5, 2.88% for batches 6 and 7, and
1.43% for batches 8 to 11 (MAP segmentation).

The decisions depend on the change prior, which is why the JSON reports a sensitivity check:

- At **0.02** per boundary, no series reaches 0.95. Qubit 108's `p(0|1)` still leans change (0.93), and
  `59:p(1|0)` and `87:p(1|0)` tip slightly toward change (0.53 and 0.51).
- At **0.3**, `108:p(1|0)` and `127:p(0|1)` would be named jitter (0.97 and 0.96), alongside the change in
  `108:p(0|1)` (0.97).

Apart from the two split series, the leading model of each series stays the same across this range; which
series clear the 0.95 bar does not.

**Hypothesis for P04, not a finding:** most of the P.C1 failure looks like jitter, which argues for a
beta-binomial null in the drift channel, while genuine level changes like qubit 108's would still need a
change-aware alarm.

## The forecasts do not deserve trust yet

The module also forecasts each next batch from the change model and scores itself: `instability` is the
posterior probability that the current level began fewer than three batches ago (with less history, it is
1). That gives 110 one-step forecasts, each with a 90% interval.

- **17 of 110 observed batches fell outside their 90% interval (15.5%, nominal 10%).**
- **14 of those 17 misses had an instability score below 0.02.** The score does not see them coming:
  accepting only forecasts scored 0.1 or less keeps 78 forecasts with 14 misses (18%).
- Most misses are in the series that lean jitter. Within a segment the change model assumes binomial
  noise, so its intervals are too narrow when the rate also wobbles.

The same forecasts are written as a TRIAD `certify-abstention` request in
[`docs/evidence/triad-request-fez.json`](evidence/triad-request-fez.json) (score = instability, incorrect
= missed), with the spec declared in the script: at most 15% misses among accepted forecasts, at least half
accepted, δ = 0.05. With these numbers we expect TRIAD to refuse a certificate, and that refusal is the
point: an independent instrument should catch QNP's overconfidence instead of QNP grading itself.

Scores in the request are rounded to six decimal places. Math libraries on Linux, macOS and Windows
differ in the last digits of the same calculation, and rounding keeps the request byte-identical on all
three so its hash can be cited. `--check` compares the analysis file numerically, to a relative 1e-9.

## Limits

- **Post hoc.** Model, priors, thresholds and the forecast score were all chosen after the pilot was
  inspected. Confirmation needs fresh sessions under P04.
- **Jitter and change are separate models.** A series can have both; the obvious next model is a change
  model with beta-binomial segments, which should also widen the forecast intervals.
- **Independence.** Batches are treated as conditionally independent given the rates. The ten series
  were measured in parallel on one device, so they are not independent of each other, which matters for
  any TRIAD certificate built from them.
- **Short series.** Twelve batches cannot separate jitter from change in several series; the module says
  so instead of choosing.
- **No labels.** "Change" means a better statistical description, not a confirmed physical event.

## Reproduce

```bash
python tools/changepoint_reanalysis.py --check   # recompute from results/ and compare byte for byte
pytest -q tests/test_changepoint.py
```

The tests check the dynamic programme against brute-force enumeration of every segmentation, synthetic
steady, stepped and jittery series, abstention, the forecast score, the TRIAD request and the committed
reanalysis.
