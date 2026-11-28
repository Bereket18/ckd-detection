# FEATURE RECOMMENDATIONS — EthioCKD-Agent

**Status:** PLANNED. These are recommendations, not implemented features.
**Basis:** the current architecture, the audit findings, and the constraint that the project must remain honest, small, and operable on limited hardware.

**Scoring conventions**

- **Difficulty:** S (days), M (1–2 weeks), L (3–6 weeks), XL (multi-month / institutional).
- **Research value:** what it contributes to credible knowledge, not to a demo.
- **User value:** benefit to a patient, community health worker, or clinician.
- **Distinctiveness:** how much it differentiates this project from a generic CKD classifier.
- **Priority:** P0 (safety/blocking), P1 (next), P2 (later), P3 (institutional horizon).

---

## Tier map

```mermaid
flowchart LR
    T1["Tier 1<br/>Essential foundations<br/>safety, contract, calibration,<br/>deployment, privacy"] --> T2["Tier 2<br/>High-value differentiators<br/>intake, bilingual result,<br/>clinician packet, offline, follow-up"]
    T2 --> T3["Tier 3<br/>Advanced research<br/>external validation, fairness,<br/>conformal, federated DP, paired multimodal"]
    T3 --> T4["Tier 4<br/>Institutional<br/>EHR/FHIR, multi-site,<br/>regulation, voice/IVR, registry"]
    T5["Tier 5<br/>Should NOT build<br/>autonomous diagnosis, LLM diagnosis,<br/>wearables, blockchain, gamification"]
    T1 -.-> T5
```

## Top 5 recommendations

1. **Minimum-evidence guard and abstention** — without it, an empty form returns HIGH. Nothing else matters until this is fixed.
2. **Calibration and honest score semantics** — the current score is a tree-vote fraction presented beside a risk band. Calibrate it or stop calling it a probability.
3. **External validation on Ethiopian data** — the project's stated purpose is Ethiopian screening; UCI-only evidence cannot support that claim.
4. **Stepped, bilingual patient intake with "I don't know"** — the highest-leverage user-facing feature, and the one the removed frontend proved is feasible.
5. **Clinician review packet (not a diagnosis)** — converts a score into something a clinician can act on, while keeping the boundary between screening and diagnosis explicit.

---

## Tier 1 — Essential foundations

### 1.1 Minimum-evidence guard and abstention
- **Problem:** All-null input returns `ckd`, score 0.736, band HIGH with 24/24 fields imputed. Partial input behaves similarly.
- **How:** Add an `EvidencePolicy` before inference. Require a clinically agreed core panel; cap the allowed imputation fraction; return `status="insufficient_data"` or `"low_evidence"` with the missing fields and no band when the threshold is not met. Batch rows get the same treatment.
- **Tech:** Python policy module, Pydantic response fields, tests for 0/24, 1/24, half-missing, core-panel-present.
- **Data:** None new; the policy thresholds need clinical review.
- **Dependencies:** None. This is the first code change.
- **Difficulty:** S–M.
- **Research value:** Medium — defines the operating envelope and prevents meaningless scores.
- **User value:** High — prevents false reassurance and false alarm from non-answers.
- **Distinctiveness:** High — most demos never implement abstention.
- **Priority:** **P0**.

### 1.2 API contract test suite and generated client
- **Problem:** Zero API tests; `TestClient` is unavailable because `httpx2` is missing; the removed frontend was the only contract guard.
- **How:** Add `httpx`/`httpx2` as a test dependency. Test every endpoint, validation failure, abstention path, batch CSV/JSON, and `/model` path redaction. Generate TypeScript types from OpenAPI in CI and fail on drift.
- **Tech:** pytest, httpx, `openapi-typescript` (frontend dev dependency), JSON Schema snapshot.
- **Data:** Tiny fixture model built in `tmp_path`; no saved bundle required.
- **Dependencies:** 1.1 for the abstention cases.
- **Difficulty:** S–M.
- **Research value:** Low.
- **User value:** Medium — fewer silent breakages.
- **Distinctiveness:** Low, but non-negotiable engineering hygiene.
- **Priority:** **P0**.

### 1.3 Score calibration and honest probability semantics
- **Problem:** `ckd_score` is the fraction of trees voting CKD, not a calibrated probability. It is displayed beside a HIGH/MODERATE band.
- **How:** Carve a validation split from training, fit isotonic or Platt calibration, report reliability/Brier before and after, and store the calibrator in the bundle. If calibration is rejected, rename the field to `risk_vote_fraction` and remove probability language everywhere.
- **Tech:** scikit-learn `CalibratedClassifierCV` or a standalone calibrator, reliability diagram, Brier decomposition.
- **Data:** Existing UCI split; external data later.
- **Dependencies:** 1.1, 1.2.
- **Difficulty:** M.
- **Research value:** High — calibration under small samples is a defensible contribution.
- **User value:** High — a number that means what it says.
- **Distinctiveness:** Medium–High.
- **Priority:** **P0**.

### 1.4 Deployment and operations baseline
- **Problem:** No Dockerfile, no reverse proxy, no TLS, no logs, no metrics, no health/readiness distinction.
- **How:** One container for the API, one static bundle, Caddy/Nginx in front, environment-based config, structured JSON logs without payloads, `/metrics`, graceful shutdown, backup/restore script.
- **Tech:** Docker/Compose, Caddy, uvicorn, Prometheus client (optional), SQLite backup.
- **Data:** None.
- **Dependencies:** 1.2, 1.5.
- **Difficulty:** M.
- **Research value:** Low.
- **User value:** Medium — reliability.
- **Distinctiveness:** Low.
- **Priority:** **P1**.

### 1.5 Model bundle manifest and reproducibility gate
- **Problem:** Artifacts are gitignored; a clean checkout cannot serve; metrics, code, and preprocessing are not tied together; rollback is manual.
- **How:** Define a bundle directory with `manifest.json` containing code commit, data hash, feature schema, metrics hash, artifact hashes, training command, and creation time. Add `scripts/verify_bundle.py` and a CI job that rebuilds from the committed UCI file and compares metrics within tolerance.
- **Tech:** SHA-256, JSON manifest, joblib, pytest, CI cache.
- **Data:** UCI committed file.
- **Dependencies:** 1.3.
- **Difficulty:** M.
- **Research value:** Medium — reproducibility is a research claim.
- **User value:** Low directly; high for trust.
- **Distinctiveness:** Medium.
- **Priority:** **P1**.

### 1.6 Thin accessible frontend foundation
- **Problem:** No frontend ships; the removed one was capable but oversized.
- **How:** Build only the shell, design tokens, route table, typed fetch wrapper, response guard, error/empty/loading states, skip link, landmarks, focus management, and a11y test harness. No charts, no query library, no state library.
- **Tech:** React 19, Vite, TypeScript strict, React Router, plain CSS tokens, Vitest, jest-axe.
- **Data:** Mock API fixtures plus the real contract.
- **Dependencies:** 1.1, 1.2, 1.3.
- **Difficulty:** M.
- **Research value:** Low.
- **User value:** High once pages exist.
- **Distinctiveness:** Medium if the restraint is visible.
- **Priority:** **P1**.

### 1.7 Consent, privacy, and data-minimisation layer
- **Problem:** No privacy notice, no consent record, no retention policy, no audit trail; the API has no auth.
- **How:** Write a plain-language privacy notice in English and Amharic. Default to no clinical payload persistence. If follow-up is enabled, store consent + random ID + minimal state in SQLite. Add retention/deletion jobs and an audit log of access, not payloads.
- **Tech:** SQLite, FastAPI dependency, background job, encryption at rest.
- **Data:** Consent text, retention policy.
- **Dependencies:** 1.4, legal/governance review.
- **Difficulty:** M–L.
- **Research value:** Low–Medium (ethics documentation).
- **User value:** High — trust and control.
- **Distinctiveness:** Medium.
- **Priority:** **P1**.

---

## Tier 2 — High-value differentiators

### 2.1 Stepped adaptive intake with "I don't know"
- **Problem:** A 24-field wall is intimidating and produces heavy imputation.
- **How:** Three to five steps grouped by what the patient knows (about you, recent labs, symptoms/history). Explain why each group matters. "I don't know" is always available and counts as missing, not zero. Show a live evidence meter and let the user review/edit before scoring.
- **Tech:** React Hook Form, step schema generated from OpenAPI, local draft in memory/sessionStorage.
- **Data:** Field metadata with patient-friendly labels, units, and help text.
- **Dependencies:** 1.6, 1.1.
- **Difficulty:** M.
- **Research value:** Medium — completion and comprehension can be measured.
- **User value:** High.
- **Distinctiveness:** High if the evidence meter is honest.
- **Priority:** **P1**.

### 2.2 Patient-readable result with bilingual copy and teach-back
- **Problem:** A band and a SHAP value are not understandable to a patient; English-only excludes many users.
- **How:** Result page answers four questions: what does this mean, why did it say that, how sure is it, what do I do next. Provide English and Amharic. Use teach-back ("Can you tell me what you understood?") and a printable summary. Show imputation count and test-set caveat.
- **Tech:** Typed content dictionary, locale switch, no i18n framework initially, print CSS.
- **Data:** Editorial copy reviewed by clinicians and translators.
- **Dependencies:** 2.1, 1.3.
- **Difficulty:** M.
- **Research value:** Medium — comprehension study.
- **User value:** Very high.
- **Distinctiveness:** High.
- **Priority:** **P1**.

### 2.3 Clinician review packet
- **Problem:** The score is not actionable in a clinic; there is no structured summary.
- **How:** Generate a one-page packet: patient-provided values, missing values, band, top factors with direction, model version, limitations, and recommended follow-up category (education only). No diagnosis, no prescription. Export HTML/PDF; do not store by default.
- **Tech:** Server-side HTML template + print CSS; PDF via browser print or WeasyPrint.
- **Data:** Same assessment; clinician-reviewed wording.
- **Dependencies:** 1.1, 1.3, 2.2.
- **Difficulty:** M.
- **Research value:** Medium — workflow acceptability.
- **User value:** High for clinicians.
- **Distinctiveness:** High.
- **Priority:** **P1**.

### 2.4 Clinic batch workflow with exception queue
- **Problem:** `scripts/predict.py` is developer-oriented; clinics need a repeatable CSV path and a way to see rows that cannot be scored.
- **How:** Upload CSV, map columns with a `DatasetSpec`, score rows, and separate `ok`, `low_evidence`, and `invalid` rows. Download scored CSV and an exception report. Enforce file-size and row limits.
- **Tech:** Existing `score_frame`, streaming CSV, FastAPI upload limits, simple HTML table.
- **Data:** Clinic export; governance agreement.
- **Dependencies:** 1.1, 1.2, 1.7.
- **Difficulty:** M.
- **Research value:** Low–Medium.
- **User value:** High for clinic staff.
- **Distinctiveness:** Medium.
- **Priority:** **P2**.

### 2.5 Offline/low-bandwidth mode
- **Problem:** Connectivity may be intermittent; a React bundle can be large.
- **How:** Measure the bundle first. Add a service worker, cache the shell and content, queue submissions when offline, and show a clear "not sent yet" state. Do not cache clinical results on shared devices without consent.
- **Tech:** Vite PWA plugin or a small service worker, IndexedDB only if justified.
- **Data:** Static content; no server state.
- **Dependencies:** 1.6, 2.1.
- **Difficulty:** M–L.
- **Research value:** Low.
- **User value:** High in low-connectivity settings.
- **Distinctiveness:** Medium.
- **Priority:** **P2**.

### 2.6 Optional follow-up and longitudinal tracking
- **Problem:** A one-off score does not support the "come back for a lab test" behaviour the product recommends.
- **How:** Opt-in only. Store consent, a random ID, the date, the band, and whether the user chose a follow-up action. Do not store raw labs by default. Provide a simple "what changed" view and a reminder the user controls.
- **Tech:** SQLite, tokenised link, minimal schema, deletion endpoint.
- **Data:** Consent and minimal state.
- **Dependencies:** 1.7, 2.2.
- **Difficulty:** L.
- **Research value:** Medium — follow-through is a real outcome.
- **User value:** High.
- **Distinctiveness:** High if privacy-preserving.
- **Priority:** **P2**.

---

## Tier 3 — Advanced research

### 3.1 External validation on St. Paul's / Ethiopian data
- **Problem:** Every metric is UCI; the Ethiopian claim is unproven.
- **How:** Obtain the dataset under a data-use agreement, map it with a real `DatasetSpec`, freeze the model, evaluate once, report discrimination, calibration, subgroup performance, and decision-curve analysis. Do not tune on the external set.
- **Tech:** Existing pipeline, frozen bundle, `predict.py`, statistical analysis.
- **Data:** St. Paul's Hospital MMC dataset (1,718 records, 19 features, per the source paper) — **not yet received**.
- **Dependencies:** Data agreement, 1.5.
- **Difficulty:** L.
- **Research value:** Very high.
- **User value:** High indirectly.
- **Distinctiveness:** Very high — this is the project's missing piece.
- **Priority:** **P1** (research track).

### 3.2 Fairness and distribution-shift evaluation
- **Problem:** No subgroup metrics; UCI may not represent the target population.
- **How:** Report sensitivity/specificity/calibration by age, sex, and available subgroup variables; test prevalence shift and missingness shift; document harms and mitigations.
- **Tech:** scikit-learn, pandas, bootstrap CIs, calibration curves.
- **Data:** UCI subgroups; Ethiopian data when available.
- **Dependencies:** 3.1.
- **Difficulty:** M–L.
- **Research value:** High.
- **User value:** High indirectly.
- **Distinctiveness:** High.
- **Priority:** **P2**.

### 3.3 Conformal prediction / uncertainty-aware referral
- **Problem:** A point probability hides uncertainty; a small test set makes bands fragile.
- **How:** Add split-conformal prediction sets or a calibrated abstention rule. Report coverage and set size. Use it to decide "screen", "uncertain → refer", "low risk".
- **Tech:** `mapie` or a small implementation, calibration split, coverage tests.
- **Data:** Existing splits; external validation later.
- **Dependencies:** 1.3, 3.1.
- **Difficulty:** M–L.
- **Research value:** High.
- **User value:** Medium–High.
- **Distinctiveness:** High.
- **Priority:** **P2**.

### 3.4 Federated simulation with DP and secure aggregation
- **Problem:** The current 3-client simulation has no privacy mechanism, no non-IID stress test, and no real site separation.
- **How:** Add DP-SGD or output perturbation, secure aggregation simulation, non-IID partitions, client drift, and honest reporting of privacy budget vs utility. Keep it a simulation.
- **Tech:** Flower, Opacus or TensorFlow Privacy, secure aggregation primitives.
- **Data:** UCI partitions; later multi-site data.
- **Dependencies:** 1.5, governance.
- **Difficulty:** XL.
- **Research value:** High if done rigorously.
- **User value:** Indirect.
- **Distinctiveness:** Medium–High.
- **Priority:** **P3**.

### 3.5 Real paired multimodal study
- **Problem:** Fusion uses synthetic pairing and loses to the tabular baseline; it is not evidence of multimodal benefit.
- **How:** Acquire genuinely paired tabular + imaging (or pathology/ultrasound) data for the same patients. Define a clinical question where imaging adds information. Pre-register the evaluation. If pairing is impossible, stop claiming multimodal benefit.
- **Tech:** Existing ResNet/fusion code as a baseline, proper patient-level splits.
- **Data:** CKD-relevant paired data — **not available**.
- **Dependencies:** Data partnership, governance.
- **Difficulty:** XL.
- **Research value:** Very high.
- **User value:** Uncertain until validated.
- **Distinctiveness:** High.
- **Priority:** **P3**.

### 3.6 XAI faithfulness and comprehension study
- **Problem:** SHAP is assumed valid and understandable; neither is tested.
- **How:** Run deletion/insertion faithfulness tests, compare explanations across model families, and conduct a small user study measuring comprehension and false reassurance. Test whether showing top factors changes decisions appropriately.
- **Tech:** SHAP, Captum (optional), mixed-methods study, pre-registered analysis.
- **Data:** Model + consented participants.
- **Dependencies:** 1.3, 2.2, ethics approval.
- **Difficulty:** L–XL.
- **Research value:** Very high.
- **User value:** High.
- **Distinctiveness:** Very high.
- **Priority:** **P3**.

---

## Tier 4 — Long-term institutional

### 4.1 EHR / FHIR integration
- **Problem:** Manual entry is slow and error-prone; clinics already have data.
- **How:** Read a FHIR `Patient`/`Observation` bundle, map to the canonical schema, require confirmation, and write back only a screening note with provenance. Start read-only.
- **Tech:** FHIR R4, HAPI or a thin client, OIDC, audit.
- **Data:** Clinic EHR with governance.
- **Dependencies:** 1.4, 1.7, clinical partnership.
- **Difficulty:** XL.
- **Research value:** Medium.
- **User value:** High for clinicians.
- **Distinctiveness:** Medium.
- **Priority:** **P3**.

### 4.2 Multi-site federated deployment
- **Problem:** The current federation is a simulation; real sites require governance, identity, and network separation.
- **How:** Site-local training, secure aggregation, central orchestration, data-use agreements, model approval at each site, and a kill switch.
- **Tech:** Flower client/server, mTLS, secure aggregation, container per site.
- **Data:** Site-local data only.
- **Dependencies:** 3.4, legal agreements, 4.1.
- **Difficulty:** XL.
- **Research value:** High.
- **User value:** Indirect.
- **Distinctiveness:** High.
- **Priority:** **P3**.

### 4.3 Clinical validation and regulatory pathway
- **Problem:** No prospective evaluation, no clinician review, no regulatory strategy.
- **How:** Define intended use, risk class, prospective silent evaluation, clinician adjudication, adverse-event reporting, and a regulatory dossier. Do not call it a diagnostic.
- **Tech:** Study protocol, statistical analysis plan, QMS documentation.
- **Data:** Prospective cohort.
- **Dependencies:** 3.1, 3.2, ethics/regulatory approval.
- **Difficulty:** XL.
- **Research value:** Very high.
- **User value:** Very high if successful.
- **Distinctiveness:** High.
- **Priority:** **P3**.

### 4.4 Amharic voice / IVR and community health worker mode
- **Problem:** Text-only interfaces exclude low-literacy users; CHWs need a fast triage script.
- **How:** Add an IVR or speech interface with a constrained questionnaire, plus a CHW mode with structured prompts and offline sync. Validate the speech recognition on local accents before claiming support.
- **Tech:** Local ASR/TTS or a vetted cloud service, Twilio/IVR, offline-first CHW app.
- **Data:** Audio consent, language data, clinical script.
- **Dependencies:** 2.1, 2.2, 1.7.
- **Difficulty:** XL.
- **Research value:** High.
- **User value:** Very high.
- **Distinctiveness:** Very high.
- **Priority:** **P3**.

### 4.5 Aggregate screening registry
- **Problem:** There is no way to see population-level screening coverage or follow-through.
- **How:** Store only aggregated, de-identified counts (assessments, bands, referrals, follow-ups) with small-cell suppression. No individual records. Publish a public dashboard and a private operational view.
- **Tech:** PostgreSQL, aggregate jobs, dashboard.
- **Data:** Aggregate counts only.
- **Dependencies:** 2.6, governance.
- **Difficulty:** L–XL.
- **Research value:** Medium.
- **User value:** Medium (public health).
- **Distinctiveness:** Medium.
- **Priority:** **P3**.

---

## Tier 5 — Should NOT build

These are rejected deliberately. Each would add risk, cost, or false credibility.

| Feature | Why not | What to do instead |
|---|---|---|
| **Autonomous diagnosis or treatment recommendation** | Outside the evidence, regulatory boundary, and safety case; a wrong recommendation can harm | Screening signal + explicit clinician referral; never prescribe |
| **LLM free-text diagnostic chatbot** | Unpredictable, hard to validate, injection-prone, and unnecessary for a 24-field questionnaire | Keep the deterministic DFA; use an LLM only for plain-language drafting with human review |
| **Continuous wearable / real-time monitoring** | No validated signal, no clinical pathway, high false-alarm burden | Periodic screening with a clinician |
| **Blockchain patient records** | Solves no real problem here; adds key-management and privacy risk | Minimal SQLite audit + standard backups |
| **Synthetic patients as validation** | Synthetic data can test plumbing but cannot establish clinical validity | Use synthetic data only for unit tests; validate on real data |
| **Gamified risk scores / streaks** | Trivialises a health decision and can incentivise engagement over accuracy | Plain, respectful progress and education |
| **Facial, voice, or video "AI diagnosis"** | No validated CKD signal; bias and privacy harms | Do not build |
| **Microservices, Kubernetes, service mesh** | One model, four endpoints, few users; operational overhead with no benefit | Modular monolith + one reverse proxy |
| **A real-time dashboard of individual patient risk** | Creates surveillance risk and false urgency | Aggregate, de-identified operational metrics only |
| **"AI confidence" percentage that is not calibrated** | Misleading; the current tree-vote fraction is already a cautionary example | Calibrated probability or explicit vote-fraction label |

---

## 6. Prioritisation matrix

| Priority | Features | Rationale |
|---|---|---|
| **P0** | 1.1 evidence guard, 1.2 API tests, 1.3 calibration | Safety and truthfulness; nothing else is trustworthy without them |
| **P1** | 1.4 deployment, 1.5 manifest, 1.6 frontend shell, 1.7 privacy, 2.1 intake, 2.2 result, 2.3 report, 3.1 external validation | Minimum credible product + the missing evidence |
| **P2** | 2.4 batch, 2.5 offline, 2.6 follow-up, 3.2 fairness, 3.3 conformal | Valuable after the core is safe |
| **P3** | 3.4 federated DP, 3.5 paired multimodal, 3.6 XAI study, 4.x institutional | Research/institutional horizon; requires partnerships |

---

## 7. What not to build first

Do not start with:

- A new dashboard or chart library.
- A chatbot or LLM layer.
- Federated deployment tooling.
- A multimodal model.
- A mobile app.
- A user account system for patients.

All of these are attractive and all of them would delay the three P0 fixes that determine whether the system is honest.
