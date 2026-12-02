# ADR 0001 — Minimum-evidence policy and abstention

- **Status:** Accepted for the prototype; **provisional pending clinical review**
- **Date:** 2026-12-02
- **Deciders:** Engineering (clinical sign-off still outstanding)
- **Related:** `TECHNICAL_DEBT.md` TD-01, `PROPOSED_ARCHITECTURE.md` §4.2,
  `DEVELOPMENT_ROADMAP.md` Phase 0

## Context

The tabular model imputes every missing feature from the training population.
That is correct for a held-out laboratory dataset, where missingness is part of
the data. It is wrong at the point of care, where an imputed value is not a
measurement and must never be presented as one.

The live failure that motivated this record: `POST /predict` with an empty body
returned `prediction="ckd"`, `ckd_score=0.736`, `risk_band="HIGH"` and
`imputation_count=24`. A confident high-risk result was produced from no
patient evidence at all. The model was behaving as designed; the service had no
policy in front of it.

## Decision

Add an `EvidencePolicy` in the service layer, evaluated **before** the model is
called. Routes, batch scoring and `score_frame` inherit it because they all go
through `ClinicalPredictionService`.

### Core panel

A row must supply every field in the core panel:

`age`, `bp`, `sc`, `hemo`, `sg`, `al`

Age and blood pressure are demographics/vitals; serum creatinine, hemoglobin,
urine specific gravity and albuminuria are the renal panel the model leans on
most. These six are a **provisional** minimum chosen to be conservative and
explainable. They are not a clinical consensus and must be reviewed by a
clinician before deployment.

### Thresholds and outcomes

| Condition | Status | Behaviour |
|---|---|---|
| No field supplied | `insufficient_data` | No model call, no prediction, no band |
| Any core field missing | `insufficient_data` | No model call, no prediction, no band |
| Imputed fraction ≥ 0.5 | `low_evidence` | Score returned, HIGH band capped at MODERATE |
| Otherwise | `ok` | Score and band returned unchanged |

The 0.5 cap is deliberately blunt: at half a screen, the row describes the
training population as much as the patient. A HIGH band from such a row is
precisely the failure this policy prevents.

### Contract

`PredictionResponse` and `BatchPredictionItem` gain:

- `status`: `ok` | `low_evidence` | `insufficient_data`
- `evidence`: `{provided, imputed, total, imputed_fraction, missing_fields, required_missing}`
- `abstention_reason`: string or null

`prediction`, `ckd_score` and `risk_band` become nullable. Existing clients that
only read valid (`ok`) responses see the same values as before; the null case is
new and is the intended safety behaviour.

## Consequences

- An empty form can no longer produce a band, in the API, batch path or
  `score_frame`.
- The model is not called for abstained rows, including inside a mixed batch.
- A `low_evidence` result is visibly capped and explains why; it cannot present
  itself as a confident HIGH screen.
- The CLI (`scripts/predict.py`) and the interactive agent still score directly
  and are **not yet gated**. Wiring them through the service or applying the
  policy locally is the immediate follow-up; until then this ADR covers the API
  and service paths only. This gap is deliberate and tracked rather than hidden.
- The thresholds are provisional. A sensitivity analysis and clinician review
  are required before any pilot.

## Alternatives considered

- **Refuse only all-null rows.** Rejected: one supplied field is not evidence
  either, and a core panel is the clinically meaningful unit.
- **Return 422 for every abstention.** Rejected for now: a 200 with an explicit
  `status` lets a client render the missing-field explanation without treating
  a normal "not enough information yet" as a server error. A future `/v1` may
  add 422 for the strict clinical client.
- **Impute silently and only lower the band.** Rejected: the prediction itself
  would still be fabricated for an empty row.
