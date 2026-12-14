"""Change-point / jitter / constant model comparison and its forecasts; no QPU calls."""

import itertools
import math
import random
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from qnp.changepoint import (
    ChangepointConfig,
    analyze_series,
    change_model,
    forecast_next,
    forecast_series,
    log_evidence_constant,
    triad_request,
)
from tools import changepoint_reanalysis

SHOTS = 4000


def _log_choose(n: int, k: int) -> float:
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def _log_segment(errors, shots) -> float:
    # Jeffreys binomial evidence for batches sharing one rate, written independently of the module.
    k, n = sum(errors), sum(shots)
    combos = sum(_log_choose(s, e) for e, s in zip(errors, shots))
    return combos + math.lgamma(k + 0.5) + math.lgamma(n - k + 0.5) - math.lgamma(n + 1) - 2 * math.lgamma(0.5)


def _brute_force(errors, shots, h):
    """Enumerate all 2**(T-1) segmentations: total log evidence and boundary probabilities."""
    t = len(errors)
    terms, marks = [], []
    for cuts in itertools.product((0, 1), repeat=t - 1):
        edges = [0] + [i + 1 for i, c in enumerate(cuts) if c] + [t]
        log_w = sum(cuts) * math.log(h) + (t - 1 - sum(cuts)) * math.log1p(-h)
        log_w += sum(_log_segment(errors[a:b], shots[a:b]) for a, b in itertools.pairwise(edges))
        terms.append(log_w)
        marks.append(cuts)
    top = max(terms)
    total = top + math.log(sum(math.exp(v - top) for v in terms))
    boundaries = [sum(math.exp(v - total) for v, cuts in zip(terms, marks) if cuts[i]) for i in range(t - 1)]
    return total, boundaries


def _binomial(rate, rng):
    return sum(rng.random() < rate for _ in range(SHOTS))


@pytest.mark.parametrize(
    "errors",
    [[40, 44, 120, 118, 41], [3, 0, 7, 2, 9, 1], [100, 100, 100, 100]],
)
def test_dynamic_programme_matches_enumeration(errors):
    shots = [SHOTS] * len(errors)
    for h in (0.05, 0.2, 0.5):
        cm = change_model(errors, shots, h)
        total, boundaries = _brute_force(errors, shots, h)
        assert cm["log_evidence_any"] == pytest.approx(total, abs=1e-9)
        assert cm["boundary_probabilities"] == pytest.approx(boundaries, abs=1e-9)


def test_constant_evidence_is_jeffreys_binomial():
    errors, shots = [10, 12], [1000, 1000]
    assert log_evidence_constant(errors, shots) == pytest.approx(_log_segment(errors, shots), abs=1e-9)


def test_steady_series_does_not_claim_change_or_jitter():
    rng = random.Random(1)
    errors = [_binomial(0.02, rng) for _ in range(12)]
    result = analyze_series("steady", errors, [SHOTS] * 12)
    assert result.decision in {"constant", "undetermined"}
    assert result.model_probabilities["constant"] > max(
        result.model_probabilities["jitter"], result.model_probabilities["change"]
    )
    assert result.located_changes == []


def test_step_is_named_and_located():
    rng = random.Random(2)
    errors = [_binomial(0.01, rng) for _ in range(6)] + [_binomial(0.03, rng) for _ in range(6)]
    result = analyze_series("step", errors, [SHOTS] * 12)
    assert result.decision == "change"
    assert result.located_changes == [5]
    assert [s["last"] for s in result.map_segments] == [5, 11]


def test_memoryless_wobble_is_jitter_not_change():
    rng = random.Random(3)
    rates = [0.02 * (0.6 if i % 2 else 1.4) for i in range(12)]
    errors = [_binomial(r, rng) for r in rates]
    result = analyze_series("wobble", errors, [SHOTS] * 12)
    assert result.model_probabilities["jitter"] > result.model_probabilities["change"]
    assert result.decision != "change"


def test_abstains_below_decision_level():
    errors = [40, 52, 38, 61, 45, 50]
    result = analyze_series("short", errors, [SHOTS] * 6, ChangepointConfig(decision_level=0.999))
    assert result.decision == "undetermined"
    assert sum(result.model_probabilities.values()) == pytest.approx(1.0)


def test_forecast_interval_and_instability():
    stable = forecast_next([80] * 8, [SHOTS] * 8, SHOTS)
    lo, hi = stable["interval"]
    assert lo < 80 < hi
    assert stable["instability"] < 0.05
    jumped = forecast_next([40] * 6 + [120], [SHOTS] * 7, SHOTS)
    assert jumped["instability"] > 0.9  # the current level began one batch ago
    assert jumped["interval"][1] > 100
    young = forecast_next([40, 41], [SHOTS] * 2, SHOTS)
    assert young["instability"] == 1.0  # less history than stable_batches


def test_forecast_series_scores_every_batch_and_builds_a_triad_request():
    a = forecast_series("a", [40] * 6 + [120] * 4, [SHOTS] * 10)
    b = forecast_series("b", [40] * 10, [SHOTS] * 10)
    assert [f["batch"] for f in a] == list(range(1, 10))
    assert a[5]["missed"] is True  # the jump to 120 was not forecast
    request = triad_request(
        {"a": a, "b": b},
        method_id="test",
        maximum_accepted_error_rate=0.1,
        minimum_coverage=0.5,
        delta=0.05,
        candidate_thresholds=[0.5, 1.0],
    )
    assert [len(s["frames"]) for s in request["sequences"]] == [9, 9]
    assert request["sequences"][0]["frames"][5] == {"score": round(a[5]["instability"], 6), "incorrect": True}


def test_triad_request_rejects_ragged_or_unordered_input():
    a = forecast_series("a", [40] * 5, [SHOTS] * 5)
    b = forecast_series("b", [40] * 6, [SHOTS] * 6)
    spec = dict(method_id="t", maximum_accepted_error_rate=0.1, minimum_coverage=0.5, delta=0.05)
    with pytest.raises(ValueError):
        triad_request({"a": a, "b": b}, candidate_thresholds=[0.5, 1.0], **spec)
    with pytest.raises(ValueError):
        triad_request({"a": a}, candidate_thresholds=[1.0, 0.5], **spec)


@pytest.mark.parametrize("bad", [[], [5], [5, -1], [5, 4001]])
def test_invalid_series_are_rejected(bad):
    with pytest.raises(ValueError):
        analyze_series("bad", bad, [SHOTS] * len(bad))


def test_module_is_standard_library_only():
    source = (Path(__file__).resolve().parents[1] / "src" / "qnp" / "changepoint.py").read_text()
    imports = {
        line.split()[1].split(".")[0]
        for line in source.splitlines()
        if line.startswith(("import ", "from ")) and not line.startswith("from __future__")
    }
    assert imports <= {"math", "dataclasses", "typing"}


def test_committed_fez_reanalysis_reproduces_from_the_recorded_pilot():
    assert changepoint_reanalysis.main(["--check"]) == 0
    analysis, request = changepoint_reanalysis.build()
    assert analysis["summary"]["decisions"] == {"change": 1, "undetermined": 9}
    changed = [s for s in analysis["series"] if s["decision"] == "change"]
    assert [s["key"] for s in changed] == ["108:p(0|1)"]
    assert changed[0]["located_changes"] == [5, 7]
    assert analysis["summary"]["forecasts_missed"] == 17
    assert set(request) == {"spec", "sequences"}  # TRIAD rejects unknown fields
    assert len(request["sequences"]) == 10
    assert {len(s["frames"]) for s in request["sequences"]} == {11}
