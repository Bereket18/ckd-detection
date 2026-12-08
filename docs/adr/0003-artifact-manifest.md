# ADR 0003 — Artifact manifests and clean-checkout bootstrap

- **Status:** Accepted
- **Date:** 2026-12-08
- **Deciders:** Engineering
- **Related:** `TECHNICAL_DEBT.md` TD-06, TD-07, TD-11;
  `docs/ARTIFACT_PROMOTION.md`

## Context

The tabular bundle lives in `saved_models/`, which is gitignored because the
binaries are large and regenerable. That is the right default for the
repository, but it created two problems:

1. **A clean checkout could not serve the API.** `ClinicalPredictionService`
   requires a model, preprocessor, SHAP background and (now) an optional
   calibrator. None of them exist until someone runs training. CI trained only
   throwaway models inside tests, so the documented serving path was never
   executed on a fresh clone.
2. **A bundle had no identity.** A model file, a preprocessor, a metrics file
   and a calibrator could be replaced independently. Nothing tied them to a
   source commit, a data file, a feature schema, or each other. The model card
   could describe a bundle that was not the one being served.

## Decision

Write a **manifest per bundle** and verify it before serving or promoting.

### Manifest

- Location: `saved_models/manifest.json`, or
  `saved_models/manifest_<suffix>.json` for `--out-suffix` bundles.
- Writer: `src/models/artifact_manifest.py`.
- Written by `scripts/train_baseline.py` **after** every artifact and the
  metrics file, so the hashes describe the files that exist.
- Fields:
  - `schema_version`
  - `generated_at`
  - `code`: commit, branch, dirty flag
  - `training`: exact command/argv, datasets, feature mode, seed, row counts
  - `data`: each source file, SHA-256, size, citation and licence
  - `schema`: feature list, count, and a hash of the list
  - `artifacts`: model, preprocessor, metrics, SHAP background, and calibrator
    when present — each with a repository-relative path, SHA-256 and size
  - `metrics`: measured scalars and the calibration method
  - `environment`: Python, platform, numpy, pandas, scikit-learn versions

The calibrator stays optional in the artifact map, so a pre-calibration bundle
remains loadable and is labelled `uncalibrated`. If the metrics file records
calibration but the calibrator file is absent (or vice versa), verification is
an error; a bundle cannot claim calibrated scores while serving raw ones.

### Verification

`scripts/verify_bundle.py` calls `verify_manifest()` and exits non-zero on any
error. It checks:

- every recorded artifact exists, and its size and SHA-256 match;
- every training data file exists and its SHA-256 matches;
- the schema hash matches the feature list;
- the preprocessor's `feature_columns` equals the manifest schema;
- the model's `n_features_in_` matches the schema;
- the manifest's metric summary matches the metrics file;
- calibration metadata and the calibrator artifact agree;
- the current git commit matches the recorded commit (unless
  `--allow-code-drift`).

Artifact, data and schema mismatches are always errors. Code drift is an error
by default because a bundle built from another revision is not the release
being claimed; `--allow-code-drift` exists for the case where only docs moved.
A dirty tree at build or verify time is a warning, not a silent pass: the
manifest records that the bundle is not tied to a clean revision.

### Bootstrap

`scripts/bootstrap_artifacts.py` is the documented clean-checkout path:

1. If a complete bundle exists and verifies, skip training.
2. Otherwise invoke `scripts/train_baseline.py` (so the recall gate and suffix
   isolation still apply), then verify.
3. Smoke-test `ClinicalPredictionService.from_artifacts()` by scoring one
   complete UCI row and requiring `status == "ok"`.

`--verify-only`, `--retrain`, `--suffix`, `--skip-smoke` and
`--allow-code-drift` cover the non-default cases.

CI runs the bootstrap and the verifier on both GitHub Actions and GitLab after
the test suite, so the documented serving path is executed on every push.

## Consequences

- A fresh clone can run `python scripts/bootstrap_artifacts.py` and reach a
  verified, servable bundle without knowing the artifact list.
- A model card, metrics file and artifact cannot silently drift apart: the
  verifier fails on a hash, schema or metric mismatch.
- The manifest can be quoted in release notes by its own SHA-256, which the
  verifier prints.
- Training is slower on CI, because the bundle is genuinely built rather than
  mocked. That cost is the point: the previous CI never exercised serving.
- The manifest is **not a signature and not a registry**. It detects accidental
  drift and makes a local bundle auditable; it does not establish who built it.
  Publishing a checksummed bundle as a release asset remains future work.

## Alternatives considered

- **Commit the binary bundle.** Rejected: large binaries, stale artifacts, and
  an implied guarantee that a regenerated model is bit-identical across
  machines and library versions.
- **Keep the manifest out of `saved_models/` and commit a release manifest.**
  Rejected for now: the artifacts are not committed, so a committed manifest
  would describe a bundle most clones do not have. Release assets are the right
  home when bundling is added.
- **Hash artifacts without writing the bundle down.** Rejected: a list of
  hashes does not say which data, schema or training command produced them, so
  it cannot explain a mismatch.
- **Treat code drift as a warning only.** Rejected as the default: the release
  claim is "this commit and this bundle belong together." The opt-out flag is
  explicit.
