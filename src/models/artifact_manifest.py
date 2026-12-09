"""Reproducible identity for one trained tabular bundle.

A model file on its own is not a release. It does not say which source
revision produced it, which data file was read, which feature order the
preprocessor expects, or whether the metrics beside it describe the same
weights. ``saved_models/`` is gitignored, so every clean checkout regenerates
those files -- and without a manifest there is no way to tell whether the
bundle being served is the one the model card describes.

This module writes a manifest that ties the bundle together:

  - the git commit and whether the tree was dirty;
  - the training command, dataset names and row counts;
  - each source file's SHA-256;
  - the feature schema and its hash;
  - every artifact's path, size and SHA-256 (including the calibrator);
  - the measured metrics and calibration method;
  - the Python/library environment.

Verification recomputes the hashes and reloads the artifacts to check that the
schema in the manifest is the schema the preprocessor and model actually use.
It is deliberately strict about artifacts and data: a mismatch is an error, not
a warning. Code drift is an error by default too, because a bundle built from a
different revision is not reproducible; ``allow_code_drift`` exists for the
case where only documentation changed.

The manifest is not a signature. It detects accidental drift and makes a local
bundle auditable, but it does not prove who built it. See
``docs/ARTIFACT_PROMOTION.md`` for the release checklist.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import joblib
import numpy as np
import pandas as pd
import sklearn

import config
from src.data.datasets import get_spec


MANIFEST_SCHEMA_VERSION = 1

# The files without which a bundle cannot serve a prediction. The calibrator is
# optional because a pre-calibration bundle still loads and is labelled
# uncalibrated at inference time.
REQUIRED_ARTIFACTS = ("model", "preprocessor", "metrics", "shap_background")
OPTIONAL_ARTIFACTS = ("calibrator",)

_METRIC_KEYS = (
    "model",
    "accuracy",
    "precision",
    "recall",
    "specificity",
    "f1",
    "auc_roc",
    "brier_score",
    "n_test",
)


def sha256_file(path: Path) -> str:
    """SHA-256 of a file, streamed so a large bundle does not sit in memory."""
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sha256_json(value: Any) -> str:
    """Stable hash for a JSON-serializable value, independent of key order."""
    encoded = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _display_path(path: Path, root: Path) -> str:
    """Repository-relative when possible; absolute only for external paths."""
    path = Path(path)
    try:
        return path.resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def _resolve_path(root: Path, value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else Path(root) / path


def _run_git(root: Path, *args: str) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None


def git_state(root: Path | None = None) -> dict:
    """Commit, branch and dirty flag, or nulls when git is unavailable.

    A container image is built from a tarball with no ``.git`` directory. CI
    passes the source revision as ``SOURCE_COMMIT`` (and optionally
    ``SOURCE_BRANCH``) so the image's manifest can still name the code it came
    from; without that, the bundle is identifiable only by its hashes.
    """
    root = Path(root or config.ROOT_DIR)
    state = {"commit": None, "branch": None, "dirty": None}
    commit = _run_git(root, "rev-parse", "HEAD")
    if commit is not None and commit.returncode == 0:
        state["commit"] = commit.stdout.strip() or None
    branch = _run_git(root, "rev-parse", "--abbrev-ref", "HEAD")
    if branch is not None and branch.returncode == 0:
        state["branch"] = branch.stdout.strip() or None
    status = _run_git(root, "status", "--porcelain")
    if status is not None and status.returncode == 0:
        state["dirty"] = bool(status.stdout.strip())

    if state["commit"] is None:
        state["commit"] = os.environ.get("SOURCE_COMMIT") or None
    if state["branch"] is None:
        state["branch"] = os.environ.get("SOURCE_BRANCH") or None
    return state


def environment() -> dict:
    """The runtime that produced the bundle, for reproducing a mismatch."""
    return {
        "python": platform.python_version(),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "scikit_learn": sklearn.__version__,
    }


def dataset_records(names: Iterable[str], root: Path | None = None) -> list[dict]:
    """One record per training source, with its hash and licensing note."""
    root = Path(root or config.ROOT_DIR)
    records = []
    for name in names:
        spec = get_spec(name)
        path = spec.resolve_path()
        if not path.exists():
            raise FileNotFoundError(
                f"Dataset {spec.name!r} is missing at {path}; cannot describe a "
                "bundle that was supposedly trained on it."
            )
        records.append(
            {
                "name": spec.name,
                "file": _display_path(path, root),
                "sha256": sha256_file(path),
                "bytes": path.stat().st_size,
                "citation": spec.citation,
                "license": spec.license,
            }
        )
    return records


def _artifact_record(path: Path, root: Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Cannot describe a missing artifact: {path}")
    return {
        "file": _display_path(path, root),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
    }


def _metrics_summary(metrics: dict | None) -> dict:
    metrics = metrics or {}
    summary = {key: metrics.get(key) for key in _METRIC_KEYS if key in metrics}
    calibration = metrics.get("calibration")
    if calibration:
        summary["calibration"] = {
            "method": calibration.get("method"),
            "selected_by": calibration.get("selected_by"),
            "decision_changes": calibration.get("decision_changes"),
        }
    else:
        summary["calibration"] = None
    return summary


def build_manifest(
    paths: dict,
    *,
    datasets: Iterable[str],
    feature_columns: Iterable[str],
    metrics: dict | None,
    training: dict | None = None,
    root: Path | None = None,
    code: dict | None = None,
    generated_at: str | None = None,
) -> dict:
    """
    Describe one bundle. Every required artifact must already exist.

    `paths` is the config.artifact_paths() mapping. The optional calibrator is
    recorded only when the file is present, so a pre-calibration bundle remains
    valid and visibly has no probability guarantee.
    """
    root = Path(root or config.ROOT_DIR)
    features = [str(column) for column in feature_columns]
    if not features:
        raise ValueError("A bundle manifest needs at least one feature column.")

    artifacts = {
        name: _artifact_record(Path(paths[name]), root)
        for name in REQUIRED_ARTIFACTS
    }
    for name in OPTIONAL_ARTIFACTS:
        path = paths.get(name)
        if path is not None and Path(path).exists():
            artifacts[name] = _artifact_record(Path(path), root)

    return {
        "schema_version": MANIFEST_SCHEMA_VERSION,
        "generated_at": generated_at
        or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "code": dict(code) if code is not None else git_state(root),
        "training": dict(training or {}),
        "data": {"datasets": dataset_records(datasets, root=root)},
        "schema": {
            "feature_count": len(features),
            "features": features,
            "sha256": sha256_json(features),
        },
        "artifacts": artifacts,
        "metrics": _metrics_summary(metrics),
        "environment": environment(),
    }


def write_manifest(manifest: dict, path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return path


def load_manifest(path: Path) -> dict:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"No bundle manifest at {path}.")
    try:
        manifest = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{path} is not valid JSON: {exc}") from exc
    if not isinstance(manifest, dict):
        raise ValueError(f"{path} does not contain a JSON object.")
    version = manifest.get("schema_version")
    if version != MANIFEST_SCHEMA_VERSION:
        raise ValueError(
            f"Unsupported manifest schema_version {version!r}; this code "
            f"understands version {MANIFEST_SCHEMA_VERSION}."
        )
    return manifest


@dataclass
class VerifyResult:
    """What verification checked, and everything that disagreed."""

    manifest_path: Path
    manifest_sha256: str | None = None
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checked: int = 0

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict:
        return {
            "ok": self.ok,
            "manifest": str(self.manifest_path),
            "manifest_sha256": self.manifest_sha256,
            "checked": self.checked,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
        }

    def summary(self) -> str:
        if self.ok:
            lines = [
                f"Bundle manifest verified: {self.manifest_path} "
                f"({self.checked} file hash(es))."
            ]
        else:
            lines = [f"Bundle verification FAILED: {self.manifest_path}"]
        lines.extend(f"  ERROR: {message}" for message in self.errors)
        lines.extend(f"  WARNING: {message}" for message in self.warnings)
        if self.manifest_sha256:
            lines.append(f"  manifest sha256: {self.manifest_sha256}")
        return "\n".join(lines)


def _verify_artifact_hashes(
    manifest: dict, root: Path, result: VerifyResult
) -> dict[str, Path]:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        result.errors.append("Manifest has no artifacts object.")
        return {}

    missing = [name for name in REQUIRED_ARTIFACTS if name not in artifacts]
    if missing:
        result.errors.append(
            "Manifest is missing required artifact(s): " + ", ".join(missing)
        )

    resolved: dict[str, Path] = {}
    for name, entry in artifacts.items():
        if not isinstance(entry, dict):
            result.errors.append(f"Artifact {name!r} is not an object.")
            continue
        file_value = entry.get("file")
        expected = entry.get("sha256")
        if not file_value or not expected:
            result.errors.append(f"Artifact {name!r} has no file or sha256.")
            continue

        path = _resolve_path(root, str(file_value))
        resolved[name] = path
        if not path.exists():
            result.errors.append(f"Artifact {name!r} is missing: {path}")
            continue

        actual = sha256_file(path)
        if actual != expected:
            result.errors.append(
                f"Artifact {name!r} hash mismatch: manifest says {expected[:12]}, "
                f"file is {actual[:12]} ({path})."
            )
        else:
            result.checked += 1

        expected_bytes = entry.get("bytes")
        if expected_bytes is not None and path.stat().st_size != int(expected_bytes):
            result.errors.append(
                f"Artifact {name!r} size mismatch: manifest says {expected_bytes}, "
                f"file is {path.stat().st_size} bytes."
            )
    return resolved


def _verify_data(
    manifest: dict, root: Path, result: VerifyResult
) -> None:
    datasets = (manifest.get("data") or {}).get("datasets") or []
    if not datasets:
        result.errors.append("Manifest records no training data.")
        return
    for record in datasets:
        if not isinstance(record, dict) or not record.get("file"):
            result.errors.append("A dataset record has no file path.")
            continue
        name = record.get("name") or record["file"]
        path = _resolve_path(root, record["file"])
        if not path.exists():
            result.errors.append(f"Training data for {name!r} is missing: {path}")
            continue
        actual = sha256_file(path)
        if actual != record.get("sha256"):
            result.errors.append(
                f"Training data for {name!r} changed since the bundle was built: "
                f"manifest says {str(record.get('sha256'))[:12]}, file is "
                f"{actual[:12]} ({path})."
            )
        else:
            result.checked += 1


def _verify_schema(
    manifest: dict, artifacts: dict[str, Path], result: VerifyResult
) -> None:
    schema = manifest.get("schema") or {}
    features = schema.get("features")
    if not isinstance(features, list) or not features:
        result.errors.append("Manifest has no feature schema.")
        return
    if schema.get("feature_count") != len(features):
        result.errors.append(
            f"Schema feature_count {schema.get('feature_count')!r} does not match "
            f"{len(features)} listed features."
        )
    if schema.get("sha256") != sha256_json(features):
        result.errors.append("Schema hash does not match the listed features.")

    preprocessor_path = artifacts.get("preprocessor")
    if preprocessor_path is not None and preprocessor_path.exists():
        try:
            preprocessor = joblib.load(preprocessor_path)
            actual = list(getattr(preprocessor, "feature_columns", []))
            if actual != features:
                result.errors.append(
                    "Preprocessor feature columns do not match the manifest schema."
                )
        except Exception as exc:  # noqa: BLE001 - report, do not crash verification
            result.errors.append(f"Could not load the preprocessor: {exc}")

    model_path = artifacts.get("model")
    if model_path is not None and model_path.exists():
        try:
            model = joblib.load(model_path)
            model_count = getattr(model, "n_features_in_", None)
            if model_count is not None and int(model_count) != len(features):
                result.errors.append(
                    f"Model expects {model_count} features but the manifest "
                    f"schema lists {len(features)}."
                )
        except Exception as exc:  # noqa: BLE001
            result.errors.append(f"Could not load the model: {exc}")


def _verify_metrics(
    manifest: dict, artifacts: dict[str, Path], result: VerifyResult
) -> None:
    path = artifacts.get("metrics")
    if path is None or not path.exists():
        return
    try:
        metrics = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        result.errors.append(f"Could not read the metrics file: {exc}")
        return

    summary = manifest.get("metrics") or {}
    for key in _METRIC_KEYS:
        if key in summary and summary[key] != metrics.get(key):
            result.errors.append(
                f"Manifest metric {key!r} does not match the metrics file."
            )

    expected_calibration = summary.get("calibration")
    actual_calibration = metrics.get("calibration")
    if expected_calibration is None:
        if actual_calibration is not None:
            result.errors.append(
                "Manifest says the bundle has no calibrator, but the metrics "
                "file records calibration."
            )
    elif not isinstance(actual_calibration, dict):
        result.errors.append(
            "Manifest records calibration, but the metrics file has none."
        )
    elif expected_calibration.get("method") != actual_calibration.get("method"):
        result.errors.append(
            "Manifest calibration method does not match the metrics file."
        )

    # A calibrated metrics record and the calibrator file must travel together.
    # Otherwise a bundle could claim calibrated scores while serving the raw
    # vote fraction, which is the exact mislabeling calibration was added to
    # prevent.
    calibrator_path = artifacts.get("calibrator")
    has_calibrator = calibrator_path is not None and calibrator_path.exists()
    if expected_calibration and not has_calibrator:
        result.errors.append(
            "Manifest records calibration but the bundle has no calibrator artifact."
        )
    if has_calibrator and not expected_calibration:
        result.errors.append(
            "Bundle includes a calibrator artifact but the manifest records no "
            "calibration."
        )


def _verify_code(
    manifest: dict, root: Path, result: VerifyResult, allow_code_drift: bool
) -> None:
    code = manifest.get("code") or {}
    recorded = code.get("commit")
    current = git_state(root)

    if not recorded:
        result.warnings.append(
            "Manifest has no code commit; the bundle cannot be tied to a source revision."
        )
    elif current.get("commit") is None:
        result.warnings.append(
            "Could not read the current git commit; code drift was not checked."
        )
    elif recorded != current["commit"] and not allow_code_drift:
        result.errors.append(
            f"Bundle was built from commit {recorded[:12]}, but the current tree "
            f"is at {current['commit'][:12]}. Retrain, check out the recorded "
            "commit, or pass --allow-code-drift if only non-artifact files changed."
        )

    if code.get("dirty"):
        result.warnings.append(
            "Bundle was built from a dirty working tree; the hashes identify the "
            "files, not a clean source revision."
        )
    if current.get("dirty"):
        result.warnings.append(
            "Working tree is dirty; artifact hashes are checked, but this is not "
            "a clean release state."
        )


def verify_manifest(
    manifest_path: Path,
    *,
    root: Path | None = None,
    allow_code_drift: bool = False,
    check_data: bool = True,
    check_code: bool = True,
) -> VerifyResult:
    """
    Recompute every recorded hash and check the bundle is internally consistent.

    Artifact, data and schema mismatches are errors. Code drift is an error
    unless `allow_code_drift`, because a bundle built from another revision is
    not the thing the release claims to be. `check_data=False` is for a copied
    bundle whose source CSV is not shipped alongside it; it does not relax any
    artifact or schema check.
    """
    root = Path(root or config.ROOT_DIR)
    manifest_path = Path(manifest_path)
    result = VerifyResult(manifest_path=manifest_path)

    try:
        manifest = load_manifest(manifest_path)
    except (FileNotFoundError, ValueError) as exc:
        result.errors.append(str(exc))
        return result

    result.manifest_sha256 = sha256_file(manifest_path)
    artifacts = _verify_artifact_hashes(manifest, root, result)
    if check_data:
        _verify_data(manifest, root, result)
    _verify_schema(manifest, artifacts, result)
    _verify_metrics(manifest, artifacts, result)
    if check_code:
        _verify_code(manifest, root, result, allow_code_drift)
    return result


def verify_bundle(suffix: str = "", **kwargs) -> VerifyResult:
    """Convenience wrapper for the default or suffixed local bundle."""
    return verify_manifest(config.manifest_path(suffix), **kwargs)
