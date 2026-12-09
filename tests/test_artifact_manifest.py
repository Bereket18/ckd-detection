"""Tests for the bundle manifest and verifier.

A manifest is only useful if it fails when the bundle changes underneath it.
These tests build a small but real bundle (real joblib files, real JSON metrics,
one real hashed dataset) and then tamper with it in each way the manifest is
supposed to notice:

  - an artifact byte changes, or a required artifact disappears;
  - the training data changes after the bundle was built;
  - the preprocessor schema no longer matches the recorded schema;
  - the metrics file and the manifest disagree;
  - the source commit moved;
  - the manifest claims a schema version this code does not understand.

They also pin down the deliberately soft case: a bundle without a calibrator is
valid and must stay loadable, with no implied probability guarantee.
"""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.append(str(Path(__file__).resolve().parents[1]))

import joblib
import pytest

import config
from src.data import datasets
from src.data.datasets import DatasetSpec
from src.models import artifact_manifest as am

FEATURES = ["age", "bp"]
CODE = {"commit": "abc123", "branch": "test", "dirty": False}
GENERATED_AT = "2026-12-08T00:00:00+00:00"

METRICS = {
    "model": "logistic_regression",
    "accuracy": 0.9,
    "precision": 0.8,
    "recall": 1.0,
    "specificity": 0.7,
    "f1": 0.8889,
    "auc_roc": 0.95,
    "brier_score": 0.1,
    "n_test": 10,
    "calibration": {
        "method": "sigmoid",
        "selected_by": "one-standard-error rule",
        "decision_changes": 0,
    },
    "provenance": {"feature_columns": FEATURES},
}


@pytest.fixture
def bundle(tmp_path):
    """A real, hashable bundle rooted in tmp_path -- no saved_models required."""
    root = tmp_path / "repo"
    saved = root / "saved_models"
    saved.mkdir(parents=True)
    data_dir = root / "data"
    data_dir.mkdir()
    data_file = data_dir / "site.csv"
    data_file.write_text("age,bp,class\n50,80,ckd\n", encoding="utf-8")
    datasets.register(DatasetSpec(name="manifest_fixture", filename=str(data_file)))
    try:
        paths = {
            "model": saved / "tabular_model.joblib",
            "preprocessor": saved / "tabular_preprocessor.joblib",
            "metrics": saved / "tabular_metrics.json",
            "shap_background": saved / "shap_background.joblib",
            "calibrator": saved / "tabular_calibrator.joblib",
        }
        joblib.dump(SimpleNamespace(n_features_in_=len(FEATURES)), paths["model"])
        joblib.dump(
            SimpleNamespace(feature_columns=list(FEATURES)), paths["preprocessor"]
        )
        joblib.dump({"background": [[0.0, 0.0]]}, paths["shap_background"])
        joblib.dump({"method": "sigmoid"}, paths["calibrator"])
        paths["metrics"].write_text(json.dumps(METRICS), encoding="utf-8")

        manifest = am.build_manifest(
            paths,
            datasets=["manifest_fixture"],
            feature_columns=FEATURES,
            metrics=METRICS,
            training={
                "command": "python scripts/train_baseline.py",
                "datasets": ["manifest_fixture"],
            },
            root=root,
            code=CODE,
            generated_at=GENERATED_AT,
        )
        manifest_path = saved / "manifest.json"
        am.write_manifest(manifest, manifest_path)
        yield root, paths, manifest_path, manifest
    finally:
        datasets.unregister("manifest_fixture")


def _verify(root, manifest_path, **kwargs):
    return am.verify_manifest(manifest_path, root=root, **kwargs)


def test_a_complete_bundle_verifies(bundle):
    root, paths, manifest_path, manifest = bundle

    result = _verify(root, manifest_path, check_code=False)

    assert result.ok, result.summary()
    # Four required artifacts, the calibrator and the dataset.
    assert result.checked == 6
    assert result.manifest_sha256 == am.sha256_file(manifest_path)
    assert manifest["environment"]["python"]
    assert manifest["training"]["datasets"] == ["manifest_fixture"]
    assert manifest["data"]["datasets"][0]["name"] == "manifest_fixture"


def test_a_bundle_without_a_calibrator_is_still_valid(bundle):
    root, paths, manifest_path, _ = bundle
    paths["calibrator"].unlink()
    uncalibrated = {k: v for k, v in METRICS.items() if k != "calibration"}
    paths["metrics"].write_text(json.dumps(uncalibrated), encoding="utf-8")
    manifest = am.build_manifest(
        paths,
        datasets=["manifest_fixture"],
        feature_columns=FEATURES,
        metrics=uncalibrated,
        root=root,
        code=CODE,
        generated_at=GENERATED_AT,
    )
    am.write_manifest(manifest, manifest_path)

    assert "calibrator" not in manifest["artifacts"]
    assert manifest["metrics"]["calibration"] is None
    result = _verify(root, manifest_path, check_code=False)
    assert result.ok, result.summary()


def test_calibration_metrics_without_a_calibrator_artifact_is_an_error(bundle):
    root, paths, manifest_path, _ = bundle
    paths["calibrator"].unlink()

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("no calibrator artifact" in error for error in result.errors)


def test_tampering_with_an_artifact_is_an_error(bundle):
    root, paths, manifest_path, _ = bundle
    paths["model"].write_bytes(b"not the model the manifest describes")

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("Artifact 'model' hash mismatch" in error for error in result.errors)


def test_a_missing_required_artifact_is_an_error(bundle):
    root, paths, manifest_path, _ = bundle
    paths["shap_background"].unlink()

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("Artifact 'shap_background' is missing" in error for error in result.errors)


def test_changed_training_data_is_an_error(bundle):
    root, _, manifest_path, manifest = bundle
    data_file = root / manifest["data"]["datasets"][0]["file"]
    data_file.write_text("age,bp,class\n99,99,notckd\n", encoding="utf-8")

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("Training data for 'manifest_fixture' changed" in error for error in result.errors)


def test_a_schema_mismatch_is_caught_even_when_hashes_match(bundle):
    root, paths, manifest_path, manifest = bundle
    joblib.dump(SimpleNamespace(feature_columns=["age"]), paths["preprocessor"])

    # Update the recorded hash so the file itself is "valid"; the point is that
    # the manifest's schema and the preprocessor disagree.
    manifest["artifacts"]["preprocessor"]["sha256"] = am.sha256_file(
        paths["preprocessor"]
    )
    manifest["artifacts"]["preprocessor"]["bytes"] = paths["preprocessor"].stat().st_size
    am.write_manifest(manifest, manifest_path)

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("Preprocessor feature columns do not match" in error for error in result.errors)


def test_manifest_metrics_must_match_the_metrics_file(bundle):
    root, _, manifest_path, manifest = bundle
    manifest["metrics"]["accuracy"] = 0.1
    am.write_manifest(manifest, manifest_path)

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("Manifest metric 'accuracy'" in error for error in result.errors)


def test_code_drift_fails_by_default_and_can_be_allowed(bundle, monkeypatch):
    root, _, manifest_path, _ = bundle
    monkeypatch.setattr(
        am,
        "git_state",
        lambda root=None: {"commit": "def456", "branch": "main", "dirty": False},
    )

    result = _verify(root, manifest_path)
    assert not result.ok
    assert any("built from commit abc123" in error for error in result.errors)

    allowed = _verify(root, manifest_path, allow_code_drift=True)
    assert allowed.ok, allowed.summary()


def test_an_unsupported_manifest_version_is_rejected(bundle):
    root, _, manifest_path, manifest = bundle
    manifest["schema_version"] = 99
    am.write_manifest(manifest, manifest_path)

    result = _verify(root, manifest_path, check_code=False)

    assert not result.ok
    assert any("Unsupported manifest schema_version" in error for error in result.errors)


def test_manifest_path_is_per_suffix():
    assert config.manifest_path("").name == "manifest.json"
    assert config.manifest_path("combined").name == "manifest_combined.json"


def test_git_state_falls_back_to_build_environment(monkeypatch):
    monkeypatch.setattr(am, "_run_git", lambda root, *args: None)
    monkeypatch.setenv("SOURCE_COMMIT", "deadbeef")
    monkeypatch.setenv("SOURCE_BRANCH", "main")

    state = am.git_state()

    assert state["commit"] == "deadbeef"
    assert state["branch"] == "main"
    assert state["dirty"] is None
