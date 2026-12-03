# ADR 0002 — Post-hoc probability calibration

- **Status:** Accepted for the prototype; **provisional pending clinical
  review**
- **Date:** 2026-12-03
- **Deciders:** Engineering (clinical sign-off still outstanding)
- **Related:** `TECHNICAL_DEBT.md` TD-04, TD-11, TD-19; `MODEL_CARD.md`;
  `docs/adr/0001-evidence-policy.md`

## Context

`ckd_score` was the model's raw `predict_proba` output. For the selected random
forest that is the fraction of trees voting CKD, not a probability: a score of
0.80 did not mean 80% of such patients have CKD. The API, CLI and agent already
said so, but a number displayed next to a risk band still invites the
probability reading.

Two constraints shaped the fix:

1. **The decision rule is measured.** Accuracy and recall describe
   `model.predict` at 0.5, and recall is gated at
   `config.MIN_ACCEPTABLE_RECALL`. Replacing the model with
   `CalibratedClassifierCV` would change the saved model and could change those
   verdicts, turning a probability fix into an unreviewed clinical change.
2. **The training set is small.** `n_train=320`, `n_test=80`. Isotonic
   regression is flexible enough to fit a 320-row sample almost perfectly while
   generalizing worse; it must therefore have to earn its complexity.

## Decision

Add a **post-hoc calibrator** that maps the model's raw score to a calibrated
probability, while leaving `model.predict` as the verdict.

### Fitting and selection

- Fit on **out-of-fold** training predictions (`StratifiedKFold`, 5 folds,
  seed 42). In-sample predictions would fit the calibrator to the model's
  optimism.
- Candidates: `none` (identity), `sigmoid` (Platt scaling), `isotonic`.
- Score each candidate by **cross-validated Brier score on the out-of-fold
  probabilities**, fitted within each fold.
- Select the **simplest method within one standard error of the best**
  (`none` → `sigmoid` → `isotonic`). The one-standard-error rule is what keeps
  isotonic regression from being selected on sampling noise.

Measured on the current split:

| Candidate | CV Brier (mean ± std) | Selected |
|---|---|---|
| none | 0.01852 ± 0.00968 | |
| sigmoid | 0.01383 ± 0.01126 | ✓ one-SE rule |
| isotonic | 0.00789 ± 0.01446 | |

Held-out test comparison:

| Score | Brier | ECE (5 bins) | Log loss |
|---|---|---|---|
| raw | 0.0214 | 0.0700 | 0.1034 |
| calibrated (sigmoid) | 0.0199 | 0.0519 | 0.0967 |

Calibration changed **0** decisions at 0.5. Raw 0.5 maps to calibrated 0.5442;
the LOW / MODERATE / HIGH bands are computed from the calibrated score.

### Artifact and contract

- `config.artifact_paths()` gains `calibrator`
  (`saved_models/tabular_calibrator.joblib`). It is **optional**: a bundle
  without one still loads.
- `ClinicalPredictionService`, `scripts/predict.py` and the interactive agent
  apply the calibrator to the score they display. The verdict remains
  `model.predict`.
- `PredictionResponse` and `BatchPredictionItem` gain
  `score_kind: "calibrated" | "uncalibrated" | null` (null on abstention). The
  CSV output gains a `score_kind` column. The model metadata exposes the
  calibrator method and the measured before/after comparison.
- `MODEL_CARD.md` renders the measured comparison, reliability table and
  decision-change count from `tabular_metrics.json`; a metrics file without a
  calibration entry renders the old uncalibrated rationale rather than a
  fabricated one.

## Consequences

- `ckd_score` can be read as a probability **for the UCI population it was
  fitted on**, and the interface says where that guarantee stops.
- Verdicts, accuracy, recall and the threshold sweep are unchanged, so the
  gate and the published decision metrics still describe what is shown.
- A calibration change is visible in the response and in CI, not only in a
  notebook.
- The calibrator is fitted on 320 rows. It is not evidence that the score is
  calibrated in an Ethiopian or any other population; that requires external
  validation.
- Calibration does **not** fix discrimination or the 80-row test set
  (TD-11), and the risk-band thresholds remain a judgement call (TD-19) even
  though they are now applied to a calibrated score.
- Re-training writes a new calibrator; the manifest work (TD-07) must hash it
  with the rest of the bundle.

## Alternatives considered

- **Wrap the model in `CalibratedClassifierCV`.** Rejected: it changes the
  saved model, and therefore the verdicts and the gated recall. That is a
  clinical change disguised as a probability fix.
- **Always use isotonic.** Rejected: it won on the fitted sample but lost on
  held-out Brier (0.0272 vs 0.0199) and changed one decision. Its CV advantage
  was not large enough to clear the one-standard-error margin.
- **Calibrate on the test split.** Rejected: that is test-set selection. The
  calibrator is fitted on training only, and the test numbers are reported, not
  used to choose.
- **Rename the field and keep the raw score.** Kept as the fallback behaviour
  (`score_kind="uncalibrated"`) for older bundles, but not chosen for new ones:
  a monotonic recalibration preserves the ranking and improves the probability
  reading with no decision change.

## Open questions

- Clinical review must confirm that displaying a calibrated probability is
  appropriate for this screening context at all.
- External validation should report calibration slope/intercept and a
  reliability curve on the target population; the current 5-bin table is a
  small-sample summary, not a local calibration claim.
