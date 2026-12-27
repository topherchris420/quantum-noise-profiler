"""Experimental change points with independent batch jitter inside segments.

Exact filtering and smoothing for a *finite* prior. Mean nodes are Jeffreys
midpoint quadrature. Each reset redraws both the mean and concentration.
No integration into QNP warnings or decisions. Intended for short series.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import lru_cache
from numbers import Integral

import numpy as np
from scipy.special import betaln, gammaln, xlogy


@dataclass(frozen=True)
class Grid:
    points: int = 1024
    concentrations: tuple[float, ...] = (250.0, 1000.0, 4000.0, 16000.0)
    binomial_mass: float = 0.5

    def __post_init__(self) -> None:
        if type(self.points) is not int or self.points < 2 or not 0 < self.binomial_mass < 1:
            raise ValueError("need at least two mean nodes and interior binomial mass")
        if not self.concentrations or any(not math.isfinite(x) or x <= 0 for x in self.concentrations):
            raise ValueError("need positive, finite concentrations")


@dataclass(frozen=True)
class Filtered:
    grid: Grid
    log_evidence: float
    starts: np.ndarray  # posterior of current segment start, zero based
    weights: np.ndarray  # joint posterior of current concentration and mean


def _integer(value: int) -> bool:
    return isinstance(value, Integral) and not isinstance(value, bool)


@lru_cache(maxsize=4)
def _nodes(grid: Grid) -> tuple[np.ndarray, np.ndarray]:
    mu = np.sin((np.arange(grid.points) + 0.5) * (math.pi / (2 * grid.points))) ** 2
    size = len(grid.concentrations)
    mass = np.array([grid.binomial_mass] + [(1 - grid.binomial_mass) / size] * size)
    return mu, mass[:, None] / grid.points


def _log_emission(grid: Grid, k: np.ndarray, n: int) -> np.ndarray:
    """Return log likelihoods, with final axes (concentration, mean)."""
    mu, _ = _nodes(grid)
    phi = np.asarray(grid.concentrations)[:, None]
    a, b = phi * mu, phi * (1 - mu)
    choose = gammaln(n + 1) - gammaln(k + 1) - gammaln(n - k + 1)
    fixed = xlogy(k, mu) + xlogy(n - k, 1 - mu)
    jitter = betaln(k + a, n - k + b) - betaln(a, b)
    return choose + np.concatenate([fixed, jitter], axis=-2)


@lru_cache(maxsize=512)
def _emission(grid: Grid, k: int, n: int) -> tuple[np.ndarray, float]:
    logs = _log_emission(grid, np.array([[k]]), n)
    offset = float(logs.max())
    return np.exp(logs - offset), offset


def filter_series(
    errors: Sequence[int], shots: Sequence[int], h: float = 0.1, grid: Grid = Grid()
) -> Iterator[Filtered]:
    """Yield each prefix posterior, including the no-change possibility."""
    if len(errors) == 0 or len(errors) != len(shots) or not 0 < h < 1:
        raise ValueError("need matched nonempty counts and an interior hazard")
    _, prior = _nodes(grid)
    joint = np.empty((0, len(prior), grid.points))
    log_z = 0.0
    for k, n in zip(errors, shots):
        if not _integer(k) or not _integer(n) or not 0 <= k <= n or n < 1:
            raise ValueError("need integer counts 0 <= errors <= shots and positive shots")
        likelihood, offset = _emission(grid, int(k), int(n))
        # Each existing start continues or supplies mass to one fresh segment.
        restart = prior * likelihood * (h if len(joint) else 1.0)
        joint = np.concatenate((joint * ((1 - h) * likelihood), restart[None, :, :]))
        norm = float(joint.sum())
        log_z += math.log(norm) + offset
        joint /= norm
        yield Filtered(grid, log_z, joint.sum(axis=(1, 2)), joint.sum(axis=0))


def posterior(
    errors: Sequence[int], shots: Sequence[int], h: float = 0.1, grid: Grid = Grid()
) -> tuple[Filtered, list[float]]:
    """Return the final filter and smoothed reset probabilities after each batch."""
    states = list(filter_series(errors, shots, h, grid))
    _, prior = _nodes(grid)
    message = np.ones_like(states[-1].weights)
    boundaries = []
    for i in range(len(states) - 1, 0, -1):
        likelihood, _ = _emission(grid, int(errors[i]), int(shots[i]))
        future = likelihood * message
        restart = h * float((prior * future).sum())
        stay = (1 - h) * future
        boundaries.append(restart / (restart + float((states[i - 1].weights * stay).sum())))
        message = stay + restart
        message /= message.max()
    return states[-1], boundaries[::-1]


@lru_cache(maxsize=8)
def _block(grid: Grid, n: int, start: int) -> np.ndarray:
    counts = np.arange(start, min(start + 128, n + 1))[:, None, None]
    return np.exp(_log_emission(grid, counts, n))


def predictive_blocks(state: Filtered, n: int) -> Iterator[np.ndarray]:
    """Next count PMF in order, conditional on the current segment continuing."""
    if not _integer(n) or n < 1:
        raise ValueError("need a positive integer shot count")
    for start in range(0, int(n) + 1, 128):
        yield np.einsum("ijk,jk->i", _block(state.grid, int(n), start), state.weights)


def forecast_next(state: Filtered, n: int, level: float = 0.9, stable_batches: int = 3) -> dict:
    """Use the released count interval convention, averaging over all states."""
    if not 0 < level < 1 or not _integer(stable_batches) or stable_batches < 1:
        raise ValueError("invalid interval level or stability window")
    tail = (1 - level) / 2
    lower = None
    total = 0.0
    index = 0
    for pmf in predictive_blocks(state, n):
        cdf = total + pmf.cumsum()
        if lower is None and cdf[-1] > tail:
            lower = index + int(np.searchsorted(cdf, tail, side="right"))
        if cdf[-1] >= 1 - tail:
            upper = index + int(np.searchsorted(cdf, 1 - tail))
            break
        total = float(cdf[-1])
        index += len(pmf)
    else:
        raise ArithmeticError("predictive CDF failed to reach the requested quantile")
    mu, _ = _nodes(state.grid)
    recent = state.starts[max(0, len(state.starts) + 1 - stable_batches) :]
    return {
        "mean_errors": float(n * (state.weights * mu).sum()),
        "interval": [lower, upper],
        "instability": 1.0 if len(state.starts) < stable_batches else min(1.0, float(recent.sum())),
    }
