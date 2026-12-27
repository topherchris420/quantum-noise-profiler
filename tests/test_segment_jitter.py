"""Independent probability-space checks for the experimental finite model."""

import itertools
import math

import numpy as np
import pytest
from scipy.stats import betabinom, binom

from qnp.segment_jitter import Grid, filter_series, forecast_next, posterior, predictive_blocks


def enumerate_partitions(errors, shots, h, grid, n):
    # Integrate each segment directly by summing independent SciPy PMFs.
    mu = np.sin(np.pi * (np.arange(grid.points) + 0.5) / (2 * grid.points)) ** 2
    distributions = [binom(n, mu)]
    rows = [binom.pmf(np.array(errors)[:, None], np.array(shots)[:, None], mu)]
    for phi in grid.concentrations:
        a, b = phi * mu, phi * (1 - mu)
        distributions.append(betabinom(n, a, b))
        rows.append(betabinom.pmf(np.array(errors)[:, None], np.array(shots)[:, None], a, b))
    emissions = np.hstack(rows)
    future = np.hstack([d.pmf(np.arange(n + 1)[:, None]) for d in distributions])
    size = len(grid.concentrations)
    prior = np.repeat([grid.binomial_mass] + [(1 - grid.binomial_mass) / size] * size, grid.points) / grid.points
    t = len(errors)
    starts, bounds, pmf = np.zeros(t), np.zeros(t - 1), np.zeros(n + 1)
    for cuts in itertools.product([0, 1], repeat=t - 1):
        ends = [0] + [i + 1 for i, cut in enumerate(cuts) if cut] + [t]
        weight = h ** sum(cuts) * (1 - h) ** (t - 1 - sum(cuts))
        for i, j in itertools.pairwise(ends):
            segment = prior * emissions[i:j].prod(axis=0)
            weight *= segment.sum()
        starts[ends[-2]] += weight
        bounds += weight * np.array(cuts)
        pmf += weight * (future @ segment) / segment.sum()
    z = starts.sum()
    return math.log(z), starts / z, bounds / z, pmf / z


@pytest.mark.parametrize("h", [0.02, 0.1, 0.7])
@pytest.mark.parametrize("errors, shots", [([0], [4]), ([0, 2, 5, 1, 0], [6, 3, 5, 8, 4]), ([3] * 12, [7] * 12)])
def test_exact_finite_model(errors, shots, h):
    grid = Grid(11, (4.0, 35.0), 0.35)
    log_z, starts, cuts, pmf = enumerate_partitions(errors, shots, h, grid, 9)
    fit, bounds = posterior(errors, shots, h, grid)
    assert fit.log_evidence == pytest.approx(log_z, abs=1e-10, rel=0)
    np.testing.assert_allclose(fit.starts, starts, atol=1e-11, rtol=0)
    np.testing.assert_allclose(bounds, cuts, atol=1e-11, rtol=0)
    actual = np.concatenate(list(predictive_blocks(fit, 9)))
    np.testing.assert_allclose(actual, pmf, atol=1e-11, rtol=0)
    assert actual.sum() == pytest.approx(1.0, abs=1e-11)
    fc = forecast_next(fit, 9)
    assert fc["mean_errors"] == pytest.approx(pmf @ np.arange(10))
    assert fc["interval"] == np.searchsorted(pmf.cumsum(), [0.05, 0.95]).tolist()
    assert fc["instability"] == pytest.approx(starts[-2:].sum())


def test_prefixes_do_not_use_future_and_cdf_spans_blocks():
    shots = [4000] * 4
    common = [3999, 4000, 3996]
    first, second = [list(filter_series([*common, k], shots)) for k in (0, 4000)]
    for a, b in zip(first[:-1], second[:-1]):
        np.testing.assert_array_equal(a.weights, b.weights)
    fc = forecast_next(first[-2], 300)
    assert 256 < fc["interval"][0] <= fc["interval"][1] <= 300
    assert forecast_next(first[-2], 5, stable_batches=1)["instability"] == 0


@pytest.mark.parametrize("errors, shots", [([], []), ([0], []), ([0], [0]), ([True], [2]), ([1.2], [2]), ([3], [2])])
def test_invalid_counts(errors, shots):
    with pytest.raises(ValueError):
        posterior(errors, shots)


def test_invalid_settings():
    with pytest.raises(ValueError):
        posterior([1], [3], h=1)
    with pytest.raises(ValueError):
        Grid(concentrations=(math.nan,))
    state, _ = posterior([1], [3])
    for invalid in (True, 1.5, 0):
        with pytest.raises(ValueError):
            forecast_next(state, invalid)
