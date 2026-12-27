"""Regression checks for the synthetic comparison. Never simulate evaluation sessions here."""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tools import segment_study as study


def test_split_keys_unique_and_development_reproducible():
    keys = [
        (seed, regime, i) for seed in study.ROOTS.values() for regime in study.REGIMES for i in range(study.CALIBRATION)
    ]
    assert len(keys) == len(set(keys))
    assert study.simulate("dev", "mixed", 1) == study.simulate("dev", "mixed", 1)


def test_interval_penalty_and_strict_low_score():
    fc = {"interval": [5, 10], "instability": 0.02}
    assert study.score(fc, 5) == study.score(fc, 10) == [1, 5, 5, 1, 0]
    assert study.score(fc, 3) == study.score(fc, 12) == [0, 5, 45, 1, 0]


def test_monitors_use_prefixes_only():
    y = study.simulate("dev", "mixed", 0)
    alt = y[:6] + [0] * 6

    def traces(data):
        return study.monitors(data, list(study.sj.filter_series(data, [study.N] * len(data))))

    np.testing.assert_array_equal(traces(y)[:, :3], traces(alt)[:, :3])


def test_premature_and_silent_are_both_failures():
    result = study.warnings(np.array([5, 6, 11, 12]), True)
    assert result["missed_including_premature"]["count"] == 2
    assert result["mean_delay_if_detected"] == 2.5
    assert result["delay_with_failures_at_six"][0] == 4.25


def test_paired_session_summary_and_common_acceptance():
    rows = np.zeros((2, 11, 2, 5), dtype=int)
    rows[0, :, 1, 0] = 1
    rows[0, 1, :, 3] = 1
    rows[1, 1, 0, 3] = 1
    result = study.forecasts(rows)
    assert result["both_le_0.1"] == {"kept": 1, "missed": {"released": 1, "segment": 0}}
    assert result["coverage"]["difference"] == [0.5, -0.48, 1.48]
