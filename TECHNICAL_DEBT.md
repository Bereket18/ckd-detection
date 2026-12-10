# TECHNICAL DEBT — EthioCKD-Agent

**As of:** 2026-12-08
**Status:** current-state register. Items marked HISTORICAL are retained for context; they are not open work unless re-opened deliberately.

**Severity:** Critical (patient harm / data loss / security), High (blocks credible use), Medium (slows delivery or erodes trust), Low (hygiene).
**Effort:** S (hours–days), M (1–2 weeks), L (3–6 weeks), XL (multi-month).

---

## 1. Debt summary

| Severity | Count | Theme |
|---|---|---|
| Critical | 3 | Empty input → HIGH; no auth; no external validation for the stated use |
| High | 9 | Calibration, API tests, artifacts, manifest, imaging/text claims, 80-row evidence, privacy, observability |
| Medium | 12 | Portability, CORS, fairness, XAI faithfulness, duplicate data, docs drift, batch limits, dependency hygiene |
| Low | 8 | Repo hygiene, stale branches, historical links, naming, license checks |

**The interest rate is not uniform.** TD-01 (all-null HIGH) is compounding: every demo, screenshot, or pilot that uses the current API can produce a confident false result. TD-07 (artifacts gitignored) is a reproducibility tax paid on every clean checkout. TD-20 (docs drift) is a trust tax paid every time a reader finds a contradiction.

---

## 2. Critical debt

### TD-01 — All-null and low-evidence input produces a HIGH-risk verdict
- **Evidence (VERIFIED, historical):** `POST /predict` with 24 nulls → `prediction="ckd"`, `ckd_score=0.7364`, `risk_band="HIGH"`, `imputation_count=24`. `age=40` alone → HIGH, 23 imputed.
- **Cause:** `TabularPreprocessor` imputes every missing numeric with the training median and every binary with the mode; the service then scored unconditionally. `imputation_count` was reported but not enforced.
- **Impact:** False reassurance or false alarm from non-answers; unusable as a screening tool; unsafe in any patient-facing context.
- **Status (2026-12-02): API, service, CLI and interactive agent FIXED.** `src/services/evidence_policy.py` runs before inference in the API, `scripts/predict.py`, and `src/agent/chatbot.py`. Empty or core-incomplete rows return `insufficient_data` with no prediction and no band; rows at or above 50% imputed return `low_evidence` and cannot present a `HIGH` band. CLI and agent regression tests now cover these paths. The policy is provisional pending clinical review — see `docs/adr/0001-evidence-policy.md`.
- **Remaining:** Clinical review and sensitivity analysis are still required before any pilot; evaluation in the CSV CLI now excludes both abstained and low-evidence rows and reports the exclusions.
- **Effort:** S–M (implementation done; clinical review outstanding).
- **Blocking:** every deployment, every patient-facing UI, every clinical claim.
- **Owner:** Backend + clinical review.

### TD-02 - No authentication or authorization
- **Evidence (VERIFIED, historical):** no auth dependency, no session, no role, no tenant in `api/`.
- **Partial (2026-12-09):** `CKD_API_TOKENS` maps opaque bearer tokens to hierarchical `viewer`/`clinician`/`admin` roles; `require_role` returns 503 when unconfigured, 401 for a missing/wrong token and 403 for an insufficient role; every decision is audited by token label, role, route, request ID and outcome without logging the token or payload. `GET /auth/whoami` exercises the gate. Tests cover parsing, refusals, hierarchy and audit redaction.
- **Still open:** OIDC or another real identity provider, token expiry/rotation, per-user identity (a shared token is not a person), rate limiting, and an authorisation decision for the prediction routes (they remain unauthenticated).
- **Fix:** At pilot-host selection, integrate OIDC with roles mapped from the IdP; retire env tokens; decide clinician-only vs kiosk for `/predict`.
- **Effort:** M-L.
- **Blocking:** any real deployment.

### TD-03 — The stated Ethiopian use case has no Ethiopian validation
- **Evidence (VERIFIED):** `src/data/datasets.py` has an `ethiopian` spec with an empty `column_map`; no Ethiopian rows; README says the data request is pending. All metrics are UCI.
- **Impact:** Clinical relevance and external validity are **NOT VERIFIED**. The project's headline framing outruns its evidence.
- **Fix:** Obtain the St. Paul's dataset under a data-use agreement, implement the real mapping, freeze the model, evaluate once, and report calibration/subgroups. Until then, label every claim as UCI-only.
- **Effort:** L (mostly partnership/legal).
- **Blocking:** clinical claims, publication claims, deployment in Ethiopia.

---

## 3. High debt

### TD-04 — `p_ckd` is not calibrated
- **Evidence (VERIFIED, historical):** `tabular_model.py` documented that `predict_proba` is the fraction of trees voting CKD. Brier was measured (0.0214) but no calibration was fitted. `MODEL_CARD.md` disclosed the caveat.
- **Status (2026-12-03): implementation FIXED.** `src/models/calibration.py` fits a post-hoc calibrator on out-of-fold training predictions, selects the simplest method within one standard error of the best cross-validated Brier score, and stores it beside the model. The current split selects sigmoid (raw 0.5 → 0.5442). Held-out Brier moved 0.0214 → 0.0199, ECE 0.0700 → 0.0519, with **0 decision changes**; the verdict remains `model.predict`. The service, CSV CLI and agent apply the calibrator and expose `score_kind` (`calibrated`/`uncalibrated`), and `MODEL_CARD.md` renders the measured comparison and reliability table. Bundles without a calibrator still load and are labelled `uncalibrated`. See `docs/adr/0002-probability-calibration.md`.
- **Remaining:** Clinical sign-off on displaying a calibrated probability, and external calibration (slope/intercept, reliability) on the target population. Calibration on UCI does not transfer automatically.
- **Effort:** S (implementation done; clinical/external validation outstanding).
- **Blocking:** patient-facing probability display.

### TD-05 — No API tests; `TestClient` is unavailable
- **Evidence (VERIFIED, historical):** `tests/` had no API test file; `TestClient` raised `RuntimeError` requiring `httpx2`, which was not in requirements. API smoke tests were run manually with a live uvicorn + `requests`.
- **Status (2026-12-02): RESOLVED.** `requirements.txt` now pins `httpx2==2.17.0`, and `tests/test_api_contract.py` exercises `/predict`, `/predict/batch` (JSON and CSV), `/health`, `/model`, validation failures, abstention, low-evidence capping, and path redaction against a real model trained in-test. The suite passes on a clean checkout with no `saved_models/` bundle.
- **Residual:** the tests do not yet cover auth, rate limits, or request-size limits, because those features do not exist (TD-02).
- **Effort:** S–M.
- **Blocking:** safe API changes.

### TD-06 — Clean checkout cannot serve the API
- **Evidence (VERIFIED, historical):** `saved_models/*` was gitignored; `ClinicalPredictionService.from_artifacts` requires model, preprocessor, and SHAP background. A fresh clone had none, and CI never exercised the documented serving path.
- **Status (2026-12-08): RESOLVED.** `scripts/bootstrap_artifacts.py` is the documented clean-checkout path: it trains when no verified bundle exists, verifies the manifest, and smoke-tests `ClinicalPredictionService` by scoring one complete UCI row. `make bootstrap` wraps it. GitHub Actions and GitLab CI both run the bootstrap plus `scripts/verify_bundle.py` after the test suite, so the serving path is executed on every push.
- **Remaining:** publishing a checksummed bundle as a release asset is not done; the bundle is regenerated per checkout.
- **Effort:** S (implementation done; release packaging separate).
- **Blocking:** reproducible demos, deployment.

### TD-07 — No model bundle manifest or registry
- **Evidence (VERIFIED, historical):** `/model` exposed SHA-256 prefixes, but no file tied the code commit, data hash, feature schema, metrics, and artifact hashes together. `metrics_history.jsonl` was append-only but not a release record.
- **Status (2026-12-08): implementation FIXED.** `src/models/artifact_manifest.py` writes `saved_models/manifest.json` (or a suffixed manifest) recording code commit/branch/dirty state, training command, dataset hashes, feature schema hash, artifact hashes including the calibrator, metric summary and environment. `scripts/verify_bundle.py` recomputes hashes, checks the preprocessor/model schema and metrics consistency, and fails on code drift by default. `docs/ARTIFACT_PROMOTION.md` is the promotion checklist and `docs/adr/0003-artifact-manifest.md` records the decision.
- **Remaining:** the manifest is local and unsigned; there is no hosted registry, release-asset publication, or signature. Rollback is manual.
- **Effort:** S (local manifest done; registry/signing separate).
- **Blocking:** auditable releases.

### TD-08 — Imaging result is not a CKD result, and the epoch count drifted
- **Evidence (VERIFIED):** the Kaggle CT classes are Cyst/Normal/Stone/Tumor, not CKD. `scripts/train_imaging.py` defaults to 8 epochs; README describes "3 epochs + class weights" for the 83.9% run. The result is labelled PROVISIONAL.
- **Impact:** Misleading multimodal narrative; unreproducible number.
- **Fix:** Rename the experiment to "kidney CT abnormality classification"; re-run on the corrected pipeline, record epochs and seed, update the model card, and stop citing it as CKD evidence.
- **Effort:** M (plus dataset download).
- **Blocking:** any multimodal claim.

### TD-09 — Text modality is synthetic
- **Evidence (VERIFIED):** `generate_synthetic_notes` creates notes from labels; TF-IDF is fit on them; 3 tests.
- **Impact:** No evidence about real clinical text; potential privacy illusion ("we handle notes") without de-identification.
- **Fix:** Remove from clinical claims. If pursued, use governed real notes, de-identification, Amharic handling, and a proper clinical NLP evaluation.
- **Effort:** XL if pursued.
- **Blocking:** text/multimodal claims.

### TD-10 — Fusion is a negative result built on synthetic pairing
- **Evidence (VERIFIED):** fusion 88.75% vs 97.5% tabular; pairing is label-consistent synthetic (seed 42 train, 43 test).
- **Impact:** The result tests plumbing, not clinical multimodal benefit; citing it as "multimodal AI" is misleading.
- **Fix:** Keep as a documented negative result; rebuild only with genuinely paired data and a clinical question where imaging adds information.
- **Effort:** XL.
- **Blocking:** multimodal claims.

### TD-11 — Evidence base is one 80-row test split
- **Evidence (VERIFIED):** `n_train=320`, `n_test=80`, single stratified split, seed 42. Wilson CIs are 4–20 points wide. No nested CV, no repeated splits, no external test.
- **Impact:** Model comparison and threshold choices are underpowered; one patient moves accuracy 1.25 points.
- **Fix:** Repeated nested CV, bootstrap CIs, external validation, pre-registered primary metric.
- **Effort:** M–L.
- **Blocking:** scientific claims.

### TD-12 — No fairness or subgroup reporting
- **Evidence (VERIFIED):** no subgroup metrics in `tabular_metrics.json` or `MODEL_CARD.md`.
- **Impact:** Unknown differential performance; a screening tool can widen disparities.
- **Fix:** Report sensitivity/specificity/calibration by available subgroups; document missing attributes; add a fairness section to the model card.
- **Effort:** M.
- **Blocking:** clinical/ethics review.

### TD-13 — No observability
- **Evidence (VERIFIED):** no structured access logs, request IDs, metrics endpoint, latency tracking, drift monitoring, or alerting.
- **Impact:** Failures and silent degradation are invisible; no data for operations.
- **Fix:** JSON logs without payloads, request IDs, `/metrics`, latency/error/abstention counters, a simple alert, and a drift report.
- **Effort:** M.
- **Blocking:** production operations.

---

## 4. Medium debt

### TD-14 - CORS is hardcoded to the removed frontend's ports
- **Evidence (VERIFIED, historical):** `api/main.py` allowed only `http://localhost:5173` and `http://127.0.0.1:5173`.
- **Status (2026-12-09): RESOLVED.** `CKD_CORS_ALLOW_ORIGINS` (comma-separated) controls the policy and the default is no origins, so no cross-origin grant exists unless a deployment asks for one. Documented in `docs/DEPLOYMENT.md`.
- **Effort:** S.

### TD-15 - Federated runner is machine-specific
- **Evidence (VERIFIED):** `src/federated/server.py` hardcodes `C:\Temp` for Ray object spilling and `ray.init(num_cpus=2)`.
- **Impact:** Fails or behaves differently on Linux/macOS; CI does not run federated training.
- **Fix:** Use a temp directory from `tempfile`, make CPU count configurable, document resource requirements.
- **Effort:** S.
- **Related (2026-12-08):** the new update contract and coordinator
  (`src/federated/contract.py`, `coordinator.py`) are portable and covered by
  `tests/test_federated_coordinator.py`; they do not depend on Ray. The Flower
  simulation above is unchanged and still machine-specific.

### TD-16 — Duplicate CT dataset copies
- **Evidence (VERIFIED):** `data/raw/kidney_ct/` and `data/raw/kidney_ct_flat/` each contain ~12,446 images; both gitignored.
- **Impact:** Disk bloat, ambiguous canonical source, slower onboarding.
- **Fix:** Choose one canonical layout, write a manifest with counts/checksums, remove the duplicate after confirmation.
- **Effort:** S.

### TD-17 - Batch endpoint has no size or row limit
- **Evidence (VERIFIED, historical):** `POST /predict/batch` accepted CSV/JSON with no explicit limit in application code.
- **Status (2026-12-09): RESOLVED.** The route checks the body against `CKD_MAX_BATCH_BYTES` (5 MB default) and the parsed rows against `CKD_MAX_BATCH_ROWS` (5,000 default) before scoring, returning 413 with the limit named. Tests cover JSON, CSV and byte limits. A reverse proxy should still impose tighter limits; the application value is a backstop.
- **Effort:** S.

### TD-18 — SHAP explanations lack faithfulness testing and imputation awareness
- **Evidence (VERIFIED):** sign-fidelity tests exist; there is no deletion/insertion faithfulness test, no global explanation, and imputed features can appear in the top three without a warning.
- **Impact:** Explanations may be arithmetically correct but misleading; patients may over-trust them.
- **Fix:** Add faithfulness tests, an "explanation uses imputed inputs" flag, and global/subgroup summaries. Do not call SHAP causal.
- **Effort:** M.

### TD-19 — Risk-band thresholds are a judgement call
- **Evidence (VERIFIED):** `RISK_BAND_BOUNDS = (0.35, 0.65)` in `config.py`; documented as a judgement, not fitted.
- **Impact:** Bands can imply clinical meaning that was never validated.
- **Fix:** Derive thresholds from a decision-curve or clinical utility analysis on validation data; label them as provisional until then.
- **Effort:** M.

### TD-20 — Documentation drift
- **Evidence (VERIFIED):** README previously said "134 tests" and "242 tests" in different places; it said imaging used 3 epochs while the script uses 8; `REPOSITORY_GOVERNANCE.md` said 475 tests; frontend docs variously said 181 and 513 tests. Some were corrected in this pass, but the class of defect remains.
- **Impact:** Readers cannot trust numbers; the project's core differentiator is honesty.
- **Fix:** Generate counts where possible; add a docs check that greps stale numbers; make each fact single-sourced; review docs in the same PR as behaviour.
- **Effort:** S–M (ongoing).

### TD-21 — No end-to-end tests after frontend removal
- **Evidence (VERIFIED):** no Playwright suite; no browser test; backend tests do not exercise HTTP.
- **Impact:** The next frontend can regress the patient journey silently.
- **Fix:** Add a small Playwright suite: complete assessment, low-evidence path, error path, report, keyboard-only flow.
- **Effort:** M.
- **Blocking:** frontend release.

### TD-22 — Dependency hygiene
- **Evidence (VERIFIED):** exact pins for direct dependencies, but no full lockfile or hashes; `httpx2` is a non-obvious test dependency; `torch==2.13.0` is large; CI installs both requirements files even though most tests do not need torch.
- **Impact:** Slow CI, supply-chain ambiguity, environment drift.
- **Fix:** Add a lockfile (pip-tools/uv) with hashes, split test/runtime/dev requirements, and document the CPU torch index.
- **Effort:** M.

### TD-23 - `/health` is not a real health check
- **Evidence (VERIFIED, historical):** it reported constants after a successful load; it did not probe the model, disk, or SHAP runtime.
- **Status (2026-12-09): RESOLVED.** `/health/live` is process liveness with no dependency call. `/health/ready` loads the service, scores a core-complete probe row with SHAP, enforces a timeout, and returns 503 when inference or explanation fails; it also reports the model version and score kind. `/health` stays as the verbose human status. Compose health-checks `/health/ready`. Tests cover success, inference failure, missing SHAP drivers, and the liveness no-op.
- **Effort:** S.

### TD-24 - No privacy/consent/retention implementation
- **Evidence (VERIFIED, historical):** no privacy notice, consent record, retention job, deletion endpoint, or audit log.
- **Partial (2026-12-09):** the notice and no-persistence baseline exist — `PRIVACY_NOTICE.md` (draft for ethics/legal review), `docs/DATA_RETENTION.md`, `GET /privacy`, and tests that single, batch and abstaining predictions write no file and that the request model has no identifier field.
- **Still open:** consent capture, a consent record, a deletion/erasure workflow, retention jobs for operator-collected logs, and an audit log. Required before a pilot stores follow-up data.
- **Impact:** Any real patient use is ethically and legally incomplete.
- **Fix:** Pilot governance: consent record and withdrawal, named retention periods with a deletion job, access control plus per-user audit (joins TD-02), and a DPIA.
- **Effort:** M-L.
- **Blocking:** real patient use.

### TD-25 - No license/security CI checks
- **Evidence (VERIFIED):** `tests.yml` runs pytest only; no dependency scan, secret scan, container scan, or license check. `License.txt` exists; README says MIT.
- **Impact:** Supply-chain and licensing issues can enter unnoticed.
- **Fix:** Add dependency/secret scanning and a license check; keep the existing test job.
- **Effort:** S.

### TD-26 - GitLab CI is quota-blocked, so the mirror is not independently tested
- **Evidence (VERIFIED, 2026-12-08):** GitLab pipelines #14 and #15 failed with `ci_quota_exceeded` before a runner started; job traces are empty. The mirror push itself succeeds and `main` is at the same commit on both remotes.
- **Impact:** The GitLab pipeline is configured to run the suite plus the bootstrap/verify steps but has not executed them. Only GitHub Actions has validated this code, so a GitLab-specific failure would be invisible.
- **Fix:** Renew the account's CI minutes or attach a self-hosted runner, then re-run a pipeline on `main`. Do not claim GitLab CI validation until a pipeline succeeds.
- **Effort:** S (configuration/account, not code).
- **Blocking:** the claim that both platforms are continuously validated.

---

## 5. Low debt and accepted debt

| ID | Item | Decision |
|---|---|---|
| TD-26 | Many stale feature branches | Keep for history; prune only with owner approval. Do not force-push or rewrite. |
| TD-27 | `.kiro/` ignored editor state | Keep ignored; it is not source. Do not add to repo. |
| TD-28 | Historical docs reference removed paths | Accepted. `docs/archive/frontend-v1/README.md` warns readers; rewriting history would be worse. |
| TD-29 | Removed frontend leaves no UI | **Accepted intentionally.** Replacement is planned; CLI/API remain. |
| TD-30 | `AUDIT.md` and `GITHUB_REPOSITORY_AUDIT.md` contain stale statements | Historical documents are frozen by policy; current docs supersede them. |
| TD-31 | Windows-first scripts (`setup.ps1`, `C:\Temp`) | Document Windows as the primary dev environment; fix hardcoded paths before Linux deployment. |
| TD-32 | No changelog/release process | Add when the first deployable bundle exists; not useful before. |
| TD-33 | Frontend docs are 265 KB of archived material | Keep; the cost is disk, the benefit is preserved reasoning. |

---

## 6. Fix order (dependency-aware)

```mermaid
flowchart LR
    A["TD-01 evidence policy"] --> B["TD-05 API tests"]
    A --> C["TD-04 calibration"]
    B --> D["TD-06 artifacts/bootstrap"]
    C --> D
    D --> E["TD-07 manifest"]
    A --> F["TD-24 privacy"]
    B --> G["TD-13 observability"]
    F --> H["TD-02 auth"]
    E --> I["TD-03 external validation"]
    C --> I
    I --> J["TD-12 fairness"]
    I --> K["TD-19 thresholds"]
    G --> L["TD-21 e2e"]
    E --> M["TD-08/09/10 research claims"]
```

**Do first:** TD-01, TD-04, TD-05, TD-06, TD-07, TD-14, TD-17 and TD-23 are
implemented, and the federated contract/coordinator prototype is in place; the
next workstream is the privacy/no-persistence foundation.
**Do before any deployment:** TD-02, TD-13, TD-24; TD-06 and TD-07 now have
working implementations but still need release packaging and signing.
**Do before any clinical claim:** TD-03, TD-11, TD-12.
**Do before any multimodal claim:** TD-08, TD-09, TD-10.

---

## 7. Debt that should not be "paid" by adding scope

Some debt is better deleted than fixed:

- The synthetic text pipeline should not be expanded into a real NLP program without a clinical question and governed data.
- The fusion model should not be tuned to beat the tabular baseline on synthetic pairing; that would optimise the wrong target.
- The federated simulation should not be scaled up on one machine and presented as multi-site evidence.
- The frontend should not be rebuilt at the old size; the replacement should be smaller.

---

## 8. Evidence and maintenance

This register is based on the audit dated 2026-11-28 and updated 2026-12-09. Re-verify any item before relying on it. The current test baseline is **399 passed, 3 warnings**. The API contract suite exists (`tests/test_api_contract.py`) and covers the abstention and calibration-marking paths; `tests/test_calibration.py` covers calibrator selection, monotonicity and reliability metrics. Update this file when an item is fixed, and link the commit or PR that fixed it.
