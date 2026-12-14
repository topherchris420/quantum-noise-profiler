"""Is a readout series steady, jittery, or did it change? Exact Bayesian answers for short binomial series.

The IBM Fez pilot rejected a constant binomial rate in 6 of 10 readout series (P.C1). A rejection says the
constant-rate model is wrong; it does not say what is right. Two different departures predict different
things for a monitor:

* **jitter**: the rate wobbles from batch to batch around a stable mean (excess variation, no memory). A
  monitor should widen its noise model, not alert.
* **change**: the rate holds at one level, moves, then holds at another (persistent episodes). A monitor
  should locate the change and forecast from the current level.

This module compares three models of one series of ``(errors, shots)`` batches by exact marginal likelihood:

``M0 constant``
    one binomial rate, Jeffreys ``Beta(1/2, 1/2)`` prior.
``M1 jitter``
    independent beta-binomial batches with mean ``mu ~ Beta(1/2, 1/2)`` and concentration ``phi`` log-uniform
    on ``[10, 10**6]`` (``phi -> inf`` recovers M0). Integrated on a grid.
``M2 change``
    a product-partition model: every boundary between batches is a change with prior probability ``h``,
    each segment has its own Jeffreys binomial rate, and at least one change occurs. Exact by dynamic
    programming over all ``2**(T-1)`` segmentations.

With equal prior odds the module reports posterior model probabilities and **abstains** (``undetermined``)
unless one model reaches the declared ``decision_level``. Change locations are reported only where the
boundary's posterior probability reaches ``locate_level``.

It also issues one-step-ahead forecasts from M2 with a **self-assessed instability score**, so that a
separate instrument (TRIAD) can test when those forecasts deserve trust; see :func:`triad_request`.

Standard library only. Nothing here calls a quantum SDK or submits jobs. Limits: batches are assumed
conditionally independent given the rates; jitter and change are not modelled together; the prior choices
(``h``, the ``phi`` range) matter for short series and are reported, not hidden.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

JEFFREYS = (0.5, 0.5)
MODELS = ("constant", "jitter", "change")


@dataclass(frozen=True)
class ChangepointConfig:
    """Declared analysis settings. Change them before looking at data, not after."""

    change_prob: float = 0.1  # prior probability of a change at each boundary between batches
    decision_level: float = 0.95  # posterior model probability needed to name a model
    locate_level: float = 0.9  # posterior boundary probability needed to report a change location
    phi_log10_range: tuple[float, float] = (1.0, 6.0)  # jitter concentration prior, log-uniform
    phi_points: int = 61
    mean_points: int = 401
    mean_window_sd: float = 60.0  # half-width of the mean grid, in binomial posterior s.d. (arcsine scale)
    forecast_level: float = 0.90  # central predictive interval used to score forecasts
    stable_batches: int = 3  # the instability score asks whether the current level has lasted this long

    def __post_init__(self) -> None:
        if not 0 < self.change_prob < 1:
            raise ValueError("change_prob must be in (0, 1)")
        if not 0.5 < self.decision_level < 1 or not 0.5 < self.locate_level < 1:
            raise ValueError("decision and location levels must be in (0.5, 1)")
        lo, hi = self.phi_log10_range
        if not lo < hi or self.phi_points < 2 or self.mean_points < 3 or self.mean_window_sd <= 0:
            raise ValueError("invalid jitter grid")
        if not 0 < self.forecast_level < 1 or self.stable_batches < 1:
            raise ValueError("invalid forecast settings")


@dataclass
class SeriesAnalysis:
    key: str
    batches: int
    pooled_rate: float
    log_evidence: dict[str, float]
    model_probabilities: dict[str, float]
    decision: str  # one of MODELS, or "undetermined"
    boundary_probabilities: list[float]  # P(change between batch i and i+1), i = 0..T-2
    located_changes: list[int]  # boundary indices meeting locate_level
    map_segments: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "batches": self.batches,
            "pooled_rate": self.pooled_rate,
            "log_evidence": self.log_evidence,
            "model_probabilities": self.model_probabilities,
            "decision": self.decision,
            "boundary_probabilities": self.boundary_probabilities,
            "located_changes": self.located_changes,
            "map_segments": self.map_segments,
        }


# --------------------------------------------------------------------------- numerics


def _log_choose(n: int, k: int) -> float:
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def _log_beta(x: float, y: float) -> float:
    return math.lgamma(x) + math.lgamma(y) - math.lgamma(x + y)


def _logsumexp(values: list[float]) -> float:
    top = max(values)
    if top == -math.inf:
        return -math.inf
    return top + math.log(math.fsum(math.exp(v - top) for v in values))


def _log1mexp(x: float) -> float:
    """log(1 - exp(x)) for x <= 0, accurate near 0."""
    if x > 0:
        raise ValueError("log1mexp needs x <= 0")
    if x == 0:
        return -math.inf
    return math.log(-math.expm1(x)) if x > -math.log(2) else math.log1p(-math.exp(x))


def _validate(errors: list[int], shots: list[int], minimum: int = 2) -> None:
    if len(errors) != len(shots) or len(errors) < minimum:
        raise ValueError(f"need at least {minimum} batches with matching errors and shots")
    for k, n in zip(errors, shots):
        if isinstance(k, bool) or isinstance(n, bool) or int(k) != k or int(n) != n:
            raise ValueError("errors and shots must be integers")
        if n < 1 or not 0 <= k <= n:
            raise ValueError("each batch needs shots >= 1 and 0 <= errors <= shots")


# --------------------------------------------------------------------------- the three models


def log_evidence_constant(errors: list[int], shots: list[int], prior=JEFFREYS) -> float:
    """log P(data | one binomial rate), rate ~ Beta(prior)."""
    _validate(errors, shots)
    k, n = sum(errors), sum(shots)
    combos = math.fsum(_log_choose(ni, ki) for ki, ni in zip(errors, shots))
    return combos + _log_beta(prior[0] + k, prior[1] + n - k) - _log_beta(*prior)


def log_evidence_jitter(errors: list[int], shots: list[int], config: ChangepointConfig | None = None) -> float:
    """log P(data | independent beta-binomial batches), integrated over mean and concentration on a grid.

    The mean uses the arcsine parameterisation ``mu = sin(theta)**2``, under which the Jeffreys prior is
    uniform in ``theta``; the grid covers ``mean_window_sd`` binomial posterior s.d. around the pooled rate,
    where effectively all of the likelihood lies. ``log10(phi)`` is uniform on ``phi_log10_range``.
    """
    config = config or ChangepointConfig()
    _validate(errors, shots)
    k_all, n_all = sum(errors), sum(shots)
    centre = math.asin(math.sqrt((k_all + 0.5) / (n_all + 1.0)))
    half = config.mean_window_sd / (2.0 * math.sqrt(n_all))
    lo, hi = max(1e-9, centre - half), min(math.pi / 2 - 1e-9, centre + half)
    m = config.mean_points
    thetas = [lo + (hi - lo) * (i + 0.5) / m for i in range(m)]
    d_theta = (hi - lo) / m
    log_prior_theta = math.log(2.0 / math.pi) + math.log(d_theta)
    a, b = config.phi_log10_range
    p = config.phi_points
    log_phis = [math.log(10.0) * (a + (b - a) * (j + 0.5) / p) for j in range(p)]
    log_prior_phi = -math.log(p)
    combos = math.fsum(_log_choose(ni, ki) for ki, ni in zip(errors, shots))
    terms = []
    for theta in thetas:
        mu = math.sin(theta) ** 2
        for log_phi in log_phis:
            phi = math.exp(log_phi)
            alpha, beta = mu * phi, (1.0 - mu) * phi
            base = _log_beta(alpha, beta)
            ll = math.fsum(_log_beta(ki + alpha, ni - ki + beta) - base for ki, ni in zip(errors, shots))
            terms.append(ll + log_prior_theta + log_prior_phi)
    return combos + _logsumexp(terms)


def _segment_table(errors: list[int], shots: list[int], h: float, prior=JEFFREYS) -> list[list[float]]:
    """w[i][j]: log weight of one segment holding batches i..j-1 (no change inside it)."""
    t = len(errors)
    log_stay = math.log1p(-h)
    w = [[-math.inf] * (t + 1) for _ in range(t + 1)]
    for i in range(t):
        k = n = 0
        combos = 0.0
        for j in range(i + 1, t + 1):
            k += errors[j - 1]
            n += shots[j - 1]
            combos += _log_choose(shots[j - 1], errors[j - 1])
            seg = combos + _log_beta(prior[0] + k, prior[1] + n - k) - _log_beta(*prior)
            w[i][j] = seg + (j - i - 1) * log_stay
    return w


def _forward(w: list[list[float]], t: int, log_h: float) -> list[float]:
    f = [-math.inf] * (t + 1)
    f[0] = 0.0
    for j in range(1, t + 1):
        f[j] = _logsumexp([f[i] + w[i][j] + (log_h if i > 0 else 0.0) for i in range(j)])
    return f


def _backward(w: list[list[float]], t: int, log_h: float) -> list[float]:
    b = [-math.inf] * (t + 1)
    b[t] = 0.0
    for i in range(t - 1, -1, -1):
        b[i] = _logsumexp([w[i][j] + (log_h if j < t else 0.0) + b[j] for j in range(i + 1, t + 1)])
    return b


def change_model(errors: list[int], shots: list[int], h: float) -> dict[str, Any]:
    """Exact product-partition posterior: evidence, boundary probabilities and the MAP segmentation."""
    _validate(errors, shots)
    if not 0 < h < 1:
        raise ValueError("h must be in (0, 1)")
    t = len(errors)
    log_h = math.log(h)
    w = _segment_table(errors, shots, h)
    f = _forward(w, t, log_h)
    b = _backward(w, t, log_h)
    total = f[t]
    no_change = w[0][t]  # one segment: (1-h)**(t-1) already inside w
    # Condition on at least one change: renormalise the prior mass of segmentations with >= 1 boundary.
    log_prior_some = _log1mexp((t - 1) * math.log1p(-h))
    log_some = total + _log1mexp(min(0.0, no_change - total))
    boundaries = [min(1.0, math.exp(f[i] + log_h + b[i] - total)) for i in range(1, t)]
    # MAP segmentation by Viterbi over the same weights.
    best = [-math.inf] * (t + 1)
    back = [0] * (t + 1)
    best[0] = 0.0
    for j in range(1, t + 1):
        for i in range(j):
            v = best[i] + w[i][j] + (log_h if i > 0 else 0.0)
            if v > best[j]:
                best[j], back[j] = v, i
    cuts, j = [], t
    while j > 0:
        cuts.append((back[j], j))
        j = back[j]
    segments = []
    for i, j in reversed(cuts):
        k, n = sum(errors[i:j]), sum(shots[i:j])
        segments.append({"first": i, "last": j - 1, "errors": k, "shots": n, "rate": (k + 0.5) / (n + 1.0)})
    return {
        "log_evidence_any": total,
        "log_evidence_some_change": log_some - log_prior_some,
        "posterior_no_change_within_model": math.exp(no_change - total),
        "boundary_probabilities": boundaries,
        "map_segments": segments,
    }


def analyze_series(
    key: str, errors: list[int], shots: list[int], config: ChangepointConfig | None = None
) -> SeriesAnalysis:
    """Compare constant, jitter and change models for one series; abstain unless one clearly wins."""
    config = config or ChangepointConfig()
    _validate(errors, shots)
    cm = change_model(errors, shots, config.change_prob)
    log_ev = {
        "constant": log_evidence_constant(errors, shots),
        "jitter": log_evidence_jitter(errors, shots, config),
        "change": cm["log_evidence_some_change"],
    }
    norm = _logsumexp(list(log_ev.values()))
    probs = {name: math.exp(v - norm) for name, v in log_ev.items()}
    winner = max(probs, key=lambda name: probs[name])
    decision = winner if probs[winner] >= config.decision_level else "undetermined"
    located = [i for i, p in enumerate(cm["boundary_probabilities"]) if p >= config.locate_level]
    return SeriesAnalysis(
        key=key,
        batches=len(errors),
        pooled_rate=sum(errors) / sum(shots),
        log_evidence=log_ev,
        model_probabilities=probs,
        decision=decision,
        boundary_probabilities=cm["boundary_probabilities"],
        located_changes=located if decision == "change" else [],
        map_segments=cm["map_segments"],
    )


# --------------------------------------------------------------------------- forecasts with a self-assessed score


def _beta_binomial_logpmf(k: int, n: int, a: float, b: float) -> float:
    return _log_choose(n, k) + _log_beta(k + a, n - k + b) - _log_beta(a, b)


def forecast_next(
    errors: list[int], shots: list[int], next_shots: int, config: ChangepointConfig | None = None
) -> dict[str, Any]:
    """Predict the next batch's error count from the change model, assuming no new change at that batch.

    Returns the central ``forecast_level`` predictive interval of the count and an ``instability`` score
    in [0, 1]: the posterior probability that the current level began fewer than ``stable_batches``
    batches ago. Smaller is safer; with less history than ``stable_batches`` the score is 1.
    """
    config = config or ChangepointConfig()
    _validate(errors, shots, minimum=1)
    if next_shots < 1:
        raise ValueError("next_shots must be >= 1")
    t = len(errors)
    log_h = math.log(config.change_prob)
    w = _segment_table(errors, shots, config.change_prob)
    f = _forward(w, t, log_h)
    # Run-length posterior: the current segment starts at batch s (0-based), s = 0..t-1.
    logs = [f[s] + (log_h if s > 0 else 0.0) + w[s][t] for s in range(t)]
    norm = _logsumexp(logs)
    start_prob = [math.exp(v - norm) for v in logs]
    recent = sum(p for s, p in enumerate(start_prob) if t - s < config.stable_batches)
    instability = 1.0 if t < config.stable_batches else min(1.0, max(0.0, recent))
    components = []
    for s, p in enumerate(start_prob):
        if p < 1e-12:
            continue
        k, n = sum(errors[s:]), sum(shots[s:])
        components.append((p, JEFFREYS[0] + k, JEFFREYS[1] + n - k))
    tail = (1.0 - config.forecast_level) / 2.0
    lo = hi = None
    cdf = 0.0
    mean = math.fsum(p * a / (a + b) for p, a, b in components) * next_shots
    for k in range(next_shots + 1):
        pmf = math.fsum(p * math.exp(_beta_binomial_logpmf(k, next_shots, a, b)) for p, a, b in components)
        before = cdf
        cdf += pmf
        if lo is None and cdf > tail:
            lo = k
        if hi is None and cdf >= 1.0 - tail:
            hi = k
            break
        if before >= 1.0:
            break
    if lo is None or hi is None:
        lo, hi = lo or 0, next_shots
    return {
        "mean_errors": mean,
        "interval": [lo, hi],
        "level": config.forecast_level,
        "instability": instability,
        "current_level_start_probabilities": start_prob,
    }


def forecast_series(
    key: str, errors: list[int], shots: list[int], config: ChangepointConfig | None = None, first: int = 1
) -> list[dict[str, Any]]:
    """Score every one-step-ahead forecast from batch ``first`` onward against the batch that followed."""
    config = config or ChangepointConfig()
    _validate(errors, shots)
    if not 1 <= first < len(errors):
        raise ValueError("first must leave at least one batch of history and one to forecast")
    out = []
    for t in range(first, len(errors)):
        fc = forecast_next(errors[:t], shots[:t], shots[t], config)
        lo, hi = fc["interval"]
        observed = errors[t]
        out.append(
            {
                "key": key,
                "batch": t,
                "history": t,
                "observed_errors": observed,
                "interval": [lo, hi],
                "mean_errors": fc["mean_errors"],
                "instability": fc["instability"],
                "missed": not lo <= observed <= hi,
            }
        )
    return out


def triad_request(
    forecasts: dict[str, list[dict[str, Any]]],
    *,
    method_id: str,
    maximum_accepted_error_rate: float,
    minimum_coverage: float,
    delta: float,
    candidate_thresholds: list[float],
    score_decimals: int = 6,
) -> dict[str, Any]:
    """Build TRIAD's ``certify-abstention`` input from scored forecasts.

    Each series is one TRIAD sequence and each forecast one frame: ``score`` is the instability (smaller
    is safer) and ``incorrect`` is whether the observed batch fell outside the forecast interval. TRIAD
    treats sequences as independent; series measured in parallel on one device are probably not, which
    the caller must state wherever the result is reported.

    Scores are rounded to ``score_decimals`` places. Floating-point libraries differ in their last
    digits across platforms; rounding keeps the request byte-identical, so its hash can be cited.
    """
    lengths = {len(v) for v in forecasts.values()}
    if not forecasts or len(lengths) != 1 or 0 in lengths:
        raise ValueError("every series needs the same, nonzero number of forecasts")
    thresholds = list(candidate_thresholds)
    if not thresholds or thresholds != sorted(set(thresholds)):
        raise ValueError("candidate thresholds must be strictly increasing and fixed in advance")
    return {
        "spec": {
            "method_id": method_id,
            "maximum_accepted_error_rate": maximum_accepted_error_rate,
            "minimum_coverage": minimum_coverage,
            "delta": delta,
            "candidate_thresholds": thresholds,
        },
        "sequences": [
            {
                "id": key,
                "frames": [
                    {"score": round(f["instability"], score_decimals), "incorrect": bool(f["missed"])} for f in rows
                ],
            }
            for key, rows in forecasts.items()
        ],
    }
