"""Offline simulation only. Run from repo root with PYTHONPATH=src python tools/segment_study.py.

Default is development. Use --evaluation to reproduce the fixed held-out analysis.
JSON goes to stdout. No pilot inputs, provider code, CLI changes, or model selection.
"""

from __future__ import annotations

import argparse
import json
import math
from statistics import NormalDist

import numpy as np

from qnp import changepoint as cp
from qnp import segment_jitter as sj

REGIMES = ("steady", "jitter", "change", "mixed", "small_mixed", "correlated")
ROOTS = {"dev": 894170031, "cal": 581239744, "eval": 752318692}
N, T, ONSET, WARM = 4000, 12, 6, 3
MODELS = ("released", "segment", "cusum")
SESSIONS = 240
CALIBRATION = 399
HAZARD = 0.1


def simulate(split, regime, index):
    seed = [ROOTS[split], REGIMES.index(regime), index]
    rng = np.random.Generator(np.random.PCG64(seed))
    mean = np.full(T, 0.02)
    if regime in ("change", "mixed", "small_mixed"):
        mean[ONSET:] += 0.002 if regime == "small_mixed" else 0.01
    if regime in ("jitter", "mixed", "small_mixed"):
        mean = rng.beta(1500 * mean, 1500 * (1 - mean))
    if regime == "correlated":
        sign = rng.choice([-1, 1])
        for i in range(T):
            if rng.random() < 0.15:
                sign *= -1
            mean[i] += 0.004 * sign
    return rng.binomial(N, mean).tolist()


def monitors(y, states):
    # Compare online latest-gap reset probabilities. Never smooth with future batches.
    shots = [N] * T
    released, segment, cusum = [], [], []
    p = (sum(y[:WARM]) + 0.5) / (N * WARM + 1)
    q = min(p + 0.01, (1 + p) / 2)
    value = 0.0
    for t in range(WARM, T):
        bounds = cp.change_model(y[: t + 1], shots[: t + 1], HAZARD)["boundary_probabilities"]
        released.append(bounds[-1])
        segment.append(float(states[t].starts[-1]))
        value = max(0.0, value + y[t] * math.log(q / p) + (N - y[t]) * math.log((1 - q) / (1 - p)))
        cusum.append(value)
    return np.array([released, segment, cusum])


def calibrate(null):
    maxima = []
    for i in range(CALIBRATION):
        y = simulate("cal", null, i)
        states = list(sj.filter_series(y, [N] * T, HAZARD))
        maxima.append(monitors(y, states).max(axis=1))
    # Strict exceedance of order statistic 380/399 targets 20/400 under exchangeability.
    return np.sort(maxima, axis=0)[379]


def score(fc, observed):
    lo, hi = fc["interval"]
    distance = max(lo - observed, observed - hi, 0)
    return [
        int(distance == 0),
        hi - lo,
        hi - lo + 20 * distance,
        int(fc["instability"] <= 0.1),
        int(fc["instability"] < 0.02),
    ]


def evaluate(y, thresholds):
    shots = [N] * T
    states = list(sj.filter_series(y, shots, HAZARD))
    old = cp.forecast_series("synthetic", y, shots, cp.ChangepointConfig(change_prob=HAZARD))
    rows = []
    for t in range(1, T):
        fc = sj.forecast_next(states[t - 1], N)
        rows.append([score(old[t - 1], y[t]), score(fc, y[t])])
    alarms = monitors(y, states) > thresholds[:, None]
    first = np.where(alarms.any(axis=1), WARM + alarms.argmax(axis=1), T)
    return rows, first


def estimate(x):
    # One independent contribution per session, including for paired differences.
    center = float(x.mean())
    margin = 1.96 * float(x.std(ddof=1)) / math.sqrt(len(x))
    return [round(v, 6) for v in (center, center - margin, center + margin)]


def fraction(flags):
    n = len(flags)
    p = float(flags.mean())
    z = NormalDist().inv_cdf(0.975)
    center = p + z**2 / (2 * n)
    margin = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2))
    limits = [(center + k * margin) / (1 + z**2 / n) for k in (-1, 1)]
    return {"count": int(flags.sum()), "n": n, "wilson95": [round(v, 6) for v in limits]}


def forecasts(rows):
    metrics = {}
    for j, key in enumerate(("coverage", "width", "interval_score")):
        values = rows[:, :, :, j].mean(axis=1)
        metrics[key] = {
            "released": estimate(values[:, 0]),
            "segment": estimate(values[:, 1]),
            "difference": estimate(values[:, 1] - values[:, 0]),
        }
    metrics["forecasts_per_model"] = int(rows.shape[0] * rows.shape[1])
    metrics["misses"] = {}
    metrics["instability_le_0.1"] = {}
    metrics["instability_lt_0.02"] = {}
    for m, name in enumerate(MODELS[:2]):
        missed = rows[:, :, m, 0] == 0
        kept = rows[:, :, m, 3] == 1
        metrics["misses"][name] = int(missed.sum())
        metrics["instability_le_0.1"][name] = {"kept": int(kept.sum()), "missed": int(missed[kept].sum())}
        low = rows[:, :, m, 4] == 1
        metrics["instability_lt_0.02"][name] = {"kept": int(low.sum()), "missed": int(missed[low].sum())}
    common = rows[:, :, :, 3].all(axis=2)
    metrics["both_le_0.1"] = {
        "kept": int(common.sum()),
        "missed": {name: int((rows[:, :, m, 0][common] == 0).sum()) for m, name in enumerate(MODELS[:2])},
    }
    return metrics


def warnings(first, shifted):
    if not shifted:
        return {"false_alert": fraction(first < T)}
    hit = (first >= ONSET) & (first < T)
    return {
        "premature": fraction(first < ONSET),
        "detected": fraction(hit),
        "silent": fraction(first == T),
        "missed_including_premature": fraction(~hit),
        "mean_delay_if_detected": round(float(first[hit].mean() - ONSET), 5) if hit.any() else None,
        "delay_with_failures_at_six": estimate(np.where(hit, first - ONSET, T - ONSET)),
    }


def resolution_check():
    """Double mean resolution on the development split only."""
    output = {}
    for points in (512, 1024, 2048):
        rows = []
        for regime in REGIMES:
            for i in range(8):
                y = simulate("dev", regime, i)
                states = list(sj.filter_series(y, [N] * T, HAZARD, sj.Grid(points)))
                for state in states[:-1]:
                    fc = sj.forecast_next(state, N)
                    rows.append([*fc["interval"], fc["mean_errors"], fc["instability"]])
        output[points] = np.array(rows)
    return {
        str(p): {
            "prefixes": len(x),
            "different_intervals_vs_2048": int((x[:, :2] != output[2048][:, :2]).any(axis=1).sum()),
            "max_abs_differences_vs_2048": np.abs(x - output[2048]).max(axis=0).tolist(),
        }
        for p, x in output.items()
        if p != 2048
    }


def run(split):
    if split not in ("eval", "dev"):
        raise ValueError("unknown split")
    size = SESSIONS if split == "eval" else 8
    thresholds = {key: calibrate(key) for key in ("steady", "jitter")}
    results = {}
    for regime in REGIMES:
        null = "steady" if regime in ("steady", "change") else "jitter"
        shifted = regime in ("change", "mixed", "small_mixed")
        samples = [evaluate(simulate(split, regime, i), thresholds[null]) for i in range(size)]
        rows = np.array([r for r, _ in samples])
        first = np.array([a for _, a in samples])
        out = {
            "null": null,
            "all": forecasts(rows),
            "monitor": {name: warnings(first[:, m], shifted) for m, name in enumerate(MODELS)},
        }
        if shifted:
            out["first_shift"] = forecasts(rows[:, ONSET - 1 : ONSET])
            out["after_first_shift"] = forecasts(rows[:, ONSET:])
        results[regime] = out
    return {
        "kind": "synthetic only",
        "dev_resolution": resolution_check(),
        "split": split,
        "roots": ROOTS,
        "sessions_per_regime": size,
        "calibration_per_null": CALIBRATION,
        "thresholds": {key: dict(zip(MODELS, v.tolist())) for key, v in thresholds.items()},
        "results": results,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evaluation", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run("eval" if args.evaluation else "dev"), indent=2, sort_keys=True, allow_nan=False))
