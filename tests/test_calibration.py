"""Unit tests for post-hoc probability calibration.

Calibration is a safety feature only if it is selected honestly and cannot
change the measured decision metrics by accident. These tests pin down:

  - a calibrator is monotonic and bounded, so it cannot reorder patients;
  - the one-standard-error rule prefers the simpler method unless a flexible one
    wins by a clear margin;
  - reliability/ECE are computed from the supplied labels, not invented;
  - a missing calibrator is an explicit pass-through, not a crash.
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import numpy as np
import pytest

from src.models import calibration


PAIRS = {
    "none": {"mean": 0.030, "std": 0.020, "folds": [0.02, 0.04, 0.03, 0.03, 0.03]},
    "sigmoid": {"mean": 0.019, "std": 0.010, "folds": [0.019] * 5},
    "isotonic": {"mean": 0.018, "std": 0.004, "folds": [0.02, 0.02, 0.01, 0.02, 0.02]},
}


def test_a_sigmoid_calibrator_is_monotonic_and_bounded():
    raw = np.array([0.05, 0.2, 0.4, 0.6, 0.8, 0.95])
    labels = np.array([0, 0, 0, 1, 1, 1])
    calibrator, _ = calibration.fit_calibrator(
        np.repeat(raw, 30),
        np.repeat(labels, 30),
        method="sigmoid",
    )

    calibrated = calibrator.transform(raw)
    assert np.all(calibrated >= 0.0) and np.all(calibrated <= 1.0)
    assert np.all(np.diff(calibrated) > 0)


def test_identity_calibration_returns_the_input_unchanged():
    calibrator = calibration.ProbabilityCalibrator(method="none")
    assert calibrator.is_calibrated is False
    assert calibrator.transform([0.1, 0.5, 0.9]) == pytest.approx([0.1, 0.5, 0.9])


def test_one_standard_error_rule_prefers_the_simpler_method():
    # Isotonic is best, but sigmoid is within one standard error of it, so the
    # simpler sigmoid wins. This is what stops isotonic from memorizing a
    # 320-row training split.
    assert calibration.select_method(PAIRS) == "sigmoid"


def test_a_clear_winner_is_not_overruled_by_the_simplicity_bias():
    results = {
        "none": {"mean": 0.050, "std": 0.010, "folds": [0.05] * 5},
        "sigmoid": {"mean": 0.040, "std": 0.010, "folds": [0.04] * 5},
        "isotonic": {"mean": 0.010, "std": 0.002, "folds": [0.01] * 5},
    }
    assert calibration.select_method(results) == "isotonic"


def test_no_calibration_wins_when_it_is_already_within_the_margin():
    results = {
        "none": {"mean": 0.020, "std": 0.004, "folds": [0.02] * 5},
        "sigmoid": {"mean": 0.0205, "std": 0.004, "folds": [0.02] * 5},
        "isotonic": {"mean": 0.021, "std": 0.004, "folds": [0.02] * 5},
    }
    assert calibration.select_method(results) == "none"


def test_cross_validation_scores_every_candidate_without_dropping_folds():
    rng = np.random.default_rng(0)
    raw = rng.uniform(0.05, 0.95, size=200)
    y = (rng.uniform(size=200) < raw).astype(int)

    results = calibration.cross_validate_calibrators(raw, y, cv=5)

    assert set(results) == set(calibration.METHOD_ORDER)
    for result in results.values():
        assert len(result["folds"]) == 5
        assert result["mean"] == pytest.approx(np.mean(result["folds"]))


def test_expected_calibration_error_is_zero_for_perfect_predictions():
    y = np.array([0, 0, 1, 1])
    probabilities = np.array([0.0, 0.0, 1.0, 1.0])
    assert calibration.expected_calibration_error(y, probabilities) == pytest.approx(0.0)


def test_expected_calibration_error_detects_overconfidence():
    # Every patient is healthy, but the score says 1.0: maximal miscalibration.
    y = np.zeros(20)
    probabilities = np.ones(20)
    assert calibration.expected_calibration_error(y, probabilities) == pytest.approx(1.0)


def test_reliability_bins_count_every_row_once():
    y = np.array([0, 1, 0, 1, 1, 0])
    probabilities = np.array([0.05, 0.15, 0.45, 0.55, 0.85, 0.95])

    rows = calibration.reliability_table(y, probabilities)
    assert sum(row["n"] for row in rows) == len(y)


def test_calibrator_round_trips_through_disk(tmp_path):
    calibrator, _ = calibration.fit_calibrator(
        [0.1, 0.2, 0.4, 0.6, 0.8, 0.9] * 20,
        [0, 0, 0, 1, 1, 1] * 20,
        method="sigmoid",
    )
    path = tmp_path / "calibrator.joblib"
    calibration.save_calibrator(calibrator, path)

    loaded = calibration.load_calibrator(path)
    assert loaded is not None
    assert loaded.method == "sigmoid"
    assert loaded.transform([0.3, 0.7]) == pytest.approx(
        calibrator.transform([0.3, 0.7])
    )


def test_loading_a_missing_calibrator_returns_none(tmp_path):
    assert calibration.load_calibrator(tmp_path / "absent.joblib") is None


def test_forced_method_is_recorded_as_forced():
    _, selection = calibration.fit_calibrator(
        [0.1, 0.4, 0.6, 0.9] * 25,
        [0, 0, 1, 1] * 25,
        method="isotonic",
    )
    assert selection.method == "isotonic"
    assert selection.selected_by == "forced"


def test_calibration_rejects_a_method_it_does_not_implement():
    with pytest.raises(ValueError, match="Unknown calibration method"):
        calibration.fit_calibrator([0.1] * 20, [0, 1] * 10, method="magic")
