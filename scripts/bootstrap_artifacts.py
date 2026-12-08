"""
Build a servable tabular bundle from a clean checkout, then prove it works.

Usage:
    python scripts/bootstrap_artifacts.py
    python scripts/bootstrap_artifacts.py --suffix combined --dataset uci,clinic
    python scripts/bootstrap_artifacts.py --retrain
    python scripts/bootstrap_artifacts.py --verify-only
    python scripts/bootstrap_artifacts.py --skip-smoke

The bootstrap is idempotent: if a complete bundle already exists and its
manifest verifies, training is skipped. Anything else -- a missing bundle, a
tampered artifact, a data file that changed, or a manifest that no longer
describes the files -- triggers a rebuild. The rebuild goes through
scripts/train_baseline.py, so the recall gate and --out-suffix isolation still
apply.

After verification, a smoke test loads ClinicalPredictionService and scores one
complete UCI row. That is the step a clean checkout previously could not do:
the tests train their own models, but nothing checked that the documented
artifact directory actually serves a request.
"""

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import config  # noqa: E402
from src.models import artifact_manifest  # noqa: E402


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Build and verify a servable tabular bundle.",
    )
    parser.add_argument(
        "--suffix", default="",
        help="Bundle suffix, matching train_baseline.py --out-suffix. Default is "
             "the bundle the agent loads.",
    )
    parser.add_argument(
        "--dataset", default="uci",
        help="Comma-separated dataset names to train on (default: uci).",
    )
    parser.add_argument(
        "--features", default="intersect", choices=["intersect", "all"],
        help="Feature mode passed to train_baseline.py (default: intersect).",
    )
    parser.add_argument(
        "--retrain", action="store_true",
        help="Rebuild even when the existing bundle verifies.",
    )
    parser.add_argument(
        "--verify-only", action="store_true",
        help="Do not train; verify the existing bundle and run the smoke test.",
    )
    parser.add_argument(
        "--allow-code-drift", action="store_true",
        help="Passed to verification: allow the current commit to differ from the "
             "one recorded in the manifest. Artifact hashes are still checked.",
    )
    parser.add_argument(
        "--skip-smoke", action="store_true",
        help="Verify hashes but do not load the service or score a row. Use for a "
             "reduced-schema experiment that cannot satisfy the core panel.",
    )
    return parser.parse_args(argv)


def _bundle_is_complete(suffix: str) -> bool:
    paths = config.artifact_paths(suffix)
    has_artifacts = all(paths[name].exists() for name in artifact_manifest.REQUIRED_ARTIFACTS)
    return has_artifacts and config.manifest_path(suffix).exists()


def _train(args) -> int:
    command = [
        sys.executable,
        str(config.ROOT_DIR / "scripts" / "train_baseline.py"),
        "--dataset", args.dataset,
        "--features", args.features,
    ]
    if args.suffix:
        command += ["--out-suffix", args.suffix]
    print("Running: " + " ".join(command))
    completed = subprocess.run(command, cwd=config.ROOT_DIR, check=False)
    if completed.returncode != 0:
        print(f"Training failed with exit code {completed.returncode}.")
    return completed.returncode


def _smoke_test(suffix: str) -> dict:
    from src.data.load_tabular import fetch_uci_ckd
    from src.services.clinical_prediction import ClinicalPredictionService

    service = ClinicalPredictionService.from_artifacts(suffix)
    features = list(service.feature_columns)
    frame = fetch_uci_ckd().dropna(subset=features)
    if frame.empty:
        raise RuntimeError(
            "The committed UCI data has no row complete enough to smoke-test "
            "this bundle's feature schema."
        )
    row = frame.iloc[0]
    payload = {
        field: (
            float(row[field])
            if field in config.NUMERIC_COLUMNS
            else str(row[field]).strip().lower()
        )
        for field in features
    }
    result = service.predict_one(payload, explain=False)
    if result["status"] != "ok" or result["prediction"] is None:
        raise RuntimeError(
            f"Service returned status={result['status']!r}, prediction="
            f"{result['prediction']!r}, required_missing="
            f"{result['evidence'].get('required_missing')}. This bundle cannot "
            "produce a screen under the evidence policy."
        )
    return result


def main(argv=None) -> int:
    args = parse_args(argv)

    if not args.verify_only:
        existing = None
        if _bundle_is_complete(args.suffix):
            existing = artifact_manifest.verify_bundle(
                args.suffix, allow_code_drift=args.allow_code_drift
            )

        if existing is not None and existing.ok and not args.retrain:
            print("Existing bundle verifies; skipping training (use --retrain to rebuild).")
        else:
            if existing is not None and not existing.ok:
                print("Existing bundle does not verify; rebuilding.")
            if _train(args) != 0:
                return 1

    result = artifact_manifest.verify_bundle(
        args.suffix, allow_code_drift=args.allow_code_drift
    )
    print(result.summary())
    if not result.ok:
        return 1

    if not args.skip_smoke:
        try:
            scored = _smoke_test(args.suffix)
        except Exception as exc:  # noqa: BLE001 - the CLI must explain, not traceback
            print(f"Smoke test FAILED: {exc}")
            return 1
        print(
            "Smoke test passed: "
            f"status={scored['status']}, prediction={scored['prediction']}, "
            f"score_kind={scored['score_kind']}, band={scored['risk_band']}."
        )

    print(f"Bundle is ready at {config.artifact_paths(args.suffix)['model'].parent}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
