"""Probability calibration for the tabular CKD baseline.

The model's raw ``predict_proba`` is a vote fraction for tree ensembles, not a
probability: a score of 0.80 does not mean 80% of such patients have CKD. This
module fits a post-hoc calibrator on out-of-fold training predictions and keeps
the decision rule untouched, so the measured accuracy and recall still describe
the verdicts that are shown.

Method selection is deliberately conservative. Isotonic regression is flexible
and often wins on the data it was fitted to, but on a 320-row training set it
can memorize noise. Candidates are therefore compared by cross-validated Brier
score on the out-of-fold predictions, and the simplest method within one
standard error of the best is selected. A calibrator is only worth shipping if
it improves held-out probability quality without changing decisions.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss
from sklearn.model_selection import StratifiedKFold, cross_val_predict


# Simplest first. Selection walks this order and stops at the first method
# whose cross-validated Brier is within one standard error of the best.
METHOD_ORDER = ("none", "sigmoid", "isotonic")


def _as_probabilities(values) -> np.ndarray:
    return np.asarray(values, dtype=float).reshape(-1)


def _as_binary(y) -> np.ndarray:
    array = np.asarray(y)
    if np.issubdtype(array.dtype, np.number):
        return (array > 0).astype(int)
    return (array == "ckd").astype(int)


def _fit_candidate(method: str, probabilities, y):
    """Fit one calibrator on already-computed probabilities."""
    p = _as_probabilities(probabilities)
    target = _as_binary(y)
    if method == "none":
        return None
    if method == "sigmoid":
        return LogisticRegression(max_iter=1000).fit(p.reshape(-1, 1), target)
    if method == "isotonic":
        return IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(
            p, target
        )
    raise ValueError(f"Unknown calibration method: {method!r}.")


def _apply_candidate(method: str, estimator, probabilities) -> np.ndarray:
    p = _as_probabilities(probabilities)
    if method == "none":
        calibrated = p
    elif method == "sigmoid":
        calibrated = estimator.predict_proba(p.reshape(-1, 1))[:, 1]
    elif method == "isotonic":
        calibrated = estimator.predict(p)
    else:  # pragma: no cover - guarded by _fit_candidate
        raise ValueError(f"Unknown calibration method: {method!r}.")
    return np.clip(np.asarray(calibrated, dtype=float), 0.0, 1.0)


@dataclass(frozen=True)
class CalibrationSelection:
    """Why a method was selected, recorded so the choice is auditable."""

    method: str
    cv_brier_mean: dict[str, float] = field(default_factory=dict)
    cv_brier_std: dict[str, float] = field(default_factory=dict)
    selected_by: str = "one-standard-error rule"

    def as_dict(self) -> dict[str, Any]:
        return {
            "method": self.method,
            "cv_brier_mean": self.cv_brier_mean,
            "cv_brier_std": self.cv_brier_std,
            "selected_by": self.selected_by,
        }


@dataclass
class ProbabilityCalibrator:
    """A fitted calibrator, or an explicit pass-through when none was chosen."""

    method: str = "none"
    estimator: Any = None
    fit_n: int = 0

    @property
    def is_calibrated(self) -> bool:
        return self.method != "none"

    def transform(self, probabilities) -> np.ndarray:
        return _apply_candidate(self.method, self.estimator, probabilities)

    def transform_one(self, probability: float) -> float:
        return float(self.transform([probability])[0])


def out_of_fold_probabilities(estimator, X, y, cv: int = 5) -> np.ndarray:
    """Raw P(CKD) for every training row, predicted by a model that did not see it.

    Calibrating on in-sample predictions would fit the calibrator to the model's
    optimism. Out-of-fold predictions give an honest picture of the scores the
    deployed model will actually emit.
    """
    target = _as_binary(y)
    n_splits = min(cv, int(np.bincount(target).min()))
    if n_splits < 2:
        raise ValueError("Need at least two rows per class to calibrate.")
    folds = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)
    probabilities = cross_val_predict(
        clone(estimator), X, target, cv=folds, method="predict_proba"
    )[:, 1]
    return probabilities


def cross_validate_calibrators(probabilities, y, cv: int = 5) -> dict[str, dict]:
    """Fold-wise Brier score for each candidate, fitted per fold.

    Returns ``{method: {"mean": float, "std": float, "folds": [float, ...]}}``.
    """
    p = _as_probabilities(probabilities)
    target = _as_binary(y)
    n_splits = min(cv, int(np.bincount(target).min()))
    if n_splits < 2:
        raise ValueError("Need at least two rows per class to calibrate.")
    folds = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42)

    results = {
        method: {"mean": 0.0, "std": 0.0, "folds": []} for method in METHOD_ORDER
    }
    for train_index, validate_index in folds.split(p.reshape(-1, 1), target):
        for method in METHOD_ORDER:
            estimator = _fit_candidate(method, p[train_index], target[train_index])
            predicted = _apply_candidate(method, estimator, p[validate_index])
            score = float(brier_score_loss(target[validate_index], predicted))
            results[method]["folds"].append(score)

    for method, result in results.items():
        values = np.asarray(result["folds"], dtype=float)
        result["mean"] = float(values.mean())
        result["std"] = float(values.std(ddof=0))
    return results


def select_method(cv_results: dict[str, dict]) -> str:
    """Simplest method within one standard error of the best Brier score.

    The one-standard-error rule exists so a more flexible calibrator has to earn
    its complexity. Isotonic regression can produce near-0/1 steps that fit the
    out-of-fold sample almost perfectly while generalizing worse; requiring a
    clear margin is what keeps that from being selected on noise.
    """
    means = {method: cv_results[method]["mean"] for method in METHOD_ORDER}
    best_method = min(means, key=means.get)
    best_mean = means[best_method]
    n_folds = len(cv_results[best_method]["folds"])
    standard_error = (
        cv_results[best_method]["std"] / np.sqrt(n_folds) if n_folds else 0.0
    )
    threshold = best_mean + standard_error
    for method in METHOD_ORDER:
        if means[method] <= threshold:
            return method
    return best_method


def fit_calibrator(
    probabilities,
    y,
    method: str | None = None,
    cv: int = 5,
) -> tuple[ProbabilityCalibrator, CalibrationSelection]:
    """Fit a calibrator on out-of-fold probabilities.

    ``method`` forces a choice (useful for tests and sensitivity analysis).
    Without it, the one-standard-error rule selects from cross-validated Brier
    scores.
    """
    p = _as_probabilities(probabilities)
    target = _as_binary(y)
    if len(p) != len(target):
        raise ValueError("probabilities and y must have the same length.")

    cv_results = cross_validate_calibrators(p, target, cv=cv)
    chosen = method or select_method(cv_results)
    if chosen not in METHOD_ORDER:
        raise ValueError(f"Unknown calibration method: {chosen!r}.")

    estimator = _fit_candidate(chosen, p, target)
    selection = CalibrationSelection(
        method=chosen,
        cv_brier_mean={
            name: round(value["mean"], 6) for name, value in cv_results.items()
        },
        cv_brier_std={
            name: round(value["std"], 6) for name, value in cv_results.items()
        },
        selected_by="forced" if method else "one-standard-error rule",
    )
    return ProbabilityCalibrator(chosen, estimator, len(p)), selection


def reliability_table(y, probabilities, bins: int = 5) -> list[dict]:
    """Binned observed-vs-predicted frequencies.

    Five bins rather than ten: the test set is small, and finer bins would show
    sampling noise as if it were miscalibration.
    """
    target = _as_binary(y)
    p = _as_probabilities(probabilities)
    edges = np.linspace(0.0, 1.0, bins + 1)
    positions = np.clip(np.digitize(p, edges[1:-1]), 0, bins - 1)
    rows = []
    for index in range(bins):
        mask = positions == index
        if not mask.any():
            continue
        rows.append(
            {
                "bin_low": round(float(edges[index]), 4),
                "bin_high": round(float(edges[index + 1]), 4),
                "n": int(mask.sum()),
                "observed": round(float(target[mask].mean()), 4),
                "predicted": round(float(p[mask].mean()), 4),
            }
        )
    return rows


def expected_calibration_error(y, probabilities, bins: int = 5) -> float:
    """Weighted mean |observed - predicted| across bins."""
    target = _as_binary(y)
    p = _as_probabilities(probabilities)
    rows = reliability_table(target, p, bins=bins)
    total = len(target)
    return float(
        sum(row["n"] / total * abs(row["observed"] - row["predicted"]) for row in rows)
    )


def score_summary(y, probabilities) -> dict:
    """Everything the model card and metrics file need about one score vector."""
    target = _as_binary(y)
    p = _as_probabilities(probabilities)
    return {
        "brier": round(float(brier_score_loss(target, p)), 6),
        "log_loss": round(float(log_loss(target, p, labels=[0, 1])), 6),
        "ece": round(expected_calibration_error(target, p), 6),
        "reliability": reliability_table(target, p),
    }


def save_calibrator(calibrator: ProbabilityCalibrator, path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(calibrator, path)


def load_calibrator(path) -> ProbabilityCalibrator | None:
    """The saved calibrator, or None when the bundle predates calibration."""
    if not path.exists():
        return None
    return joblib.load(path)
