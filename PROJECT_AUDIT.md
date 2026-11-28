# PROJECT_AUDIT — EthioCKD-Agent

**Audit date:** 2026-11-28
**Repository:** `C:\Users\berek\Desktop\ckd-federated-agent\ckd-detection`
**Branch at audit start:** `main` (`3ae6c3c`)
**Audit branch:** `chore/remove-legacy-frontend`
**Scope:** full read-only investigation, safe execution of the existing test suite and live API, removal of the legacy frontend, post-removal verification, and forward-looking documentation. No new product features were built.

**Evidence labels used throughout**

| Label | Meaning |
|---|---|
| **VERIFIED** | Reproduced in this audit by running the code, or read directly from the artifact that produced the number |
| **PROVISIONAL** | Reported by an earlier run, but not reproducible today without an external dataset or changed code |
| **HISTORICAL** | A past state, retained for the record and not a current capability |
| **SIMULATION** | Executed locally as a simulation, not a real deployment |
| **PLANNED** | Proposed future work, not implemented |
| **NOT VERIFIED** | Asserted or assumed somewhere, but not established by evidence |

---

## 1. Executive summary

EthioCKD-Agent is a **research prototype for tabular CKD risk screening**, not a clinical product. Its strongest assets are engineering honesty, a leak-free tabular pipeline, a tested SHAP layer, a working FastAPI contract, and unusually good documentation of its own past defects. Its weakest points are **tiny data, no external validation, no calibration, no API tests, no authentication, and dangerous behaviour on empty input**.

The legacy React frontend was a substantial, well-tested application (513 tests, strict TypeScript, zero-warning ESLint), but it was removed on 2026-11-28 as a scope decision. The backend does not depend on it. After removal, the repository still passes all **242 backend tests** and serves the same four API endpoints.

The single most important finding is a **patient-safety bug in the live inference path**:

> `POST /predict` with all 24 fields set to `null` returns `prediction: "ckd"`, `ckd_score: 0.736`, `risk_band: "HIGH"`, and `imputation_count: 24`.

The service imputes every missing field from the training population and then presents a confident verdict. The response does report `imputation_count`, but nothing blocks or downgrades the result. This is a **P0** issue for any use beyond internal experimentation. It was discovered during this audit and is documented, not silently fixed, because the brief was removal + audit, not feature work.

**Current-state score: 3.7 / 10.** If the removed frontend is counted at its pre-removal quality (7/10), the historical snapshot is 4.1/10. The difference is not a quality judgment on the frontend; it records that the repository currently ships no web UI.

---

## 2. What the system actually is

```mermaid
flowchart LR
    CLI["CLI agent<br/>src/agent/chatbot.py"]
    API["FastAPI service<br/>api/"]
    SVC["ClinicalPredictionService<br/>src/services/clinical_prediction.py"]
    PRE["TabularPreprocessor<br/>src/data/preprocess.py"]
    MODEL["RandomForestClassifier<br/>100 trees, max_depth=3"]
    SHAP["SHAP explainer<br/>src/explain/shap_utils.py"]
    ART[("saved_models/<br/>joblib artifacts + metrics")]

    CLI --> SVC
    API --> SVC
    SVC --> PRE
    PRE --> MODEL
    MODEL --> SHAP
    ART -.-> SVC
    ART -.-> MODEL

    subgraph RESEARCH["Research-only modules — not active inference inputs"]
        IMG["Imaging<br/>ResNet-18"]
        TXT["Text<br/>TF-IDF on synthetic notes"]
        FUS["Fusion<br/>tabular + image + text"]
        FED["Federated<br/>Flower FedAvg simulation"]
    end

    IMG -.-> FUS
    TXT -.-> FUS
    FED -.-> MODEL
```

**VERIFIED**
- The only production-like inference path is the tabular random forest. Imaging, text, fusion, and federated models are not loaded by `ClinicalPredictionService`.
- Four HTTP endpoints exist: `GET /health`, `GET /model`, `POST /predict`, `POST /predict/batch`.
- There is no database, no authentication, no patient record persistence, and no frontend.

**SIMULATION**
- Federated learning is three Flower clients on one machine. It is not a multi-hospital deployment.
- Multimodal pairing is label-consistent synthetic pairing, not real per-patient correspondence.

**PROVISIONAL**
- Imaging (83.9%) and fusion (88.75%) numbers come from earlier runs and cannot be reproduced without the Kaggle CT dataset and, for fusion, the original pairing state.
- The Ethiopian dataset is a registered placeholder with no data and no validated column mapping.

---

## 3. Audit method and evidence collected

### 3.1 Read-only inspection

Inspected: `config.py`, `api/**`, `src/**`, `scripts/**`, `tests/**`, `notebooks/**`, `saved_models/**`, `data/README.md`, `README.md`, `MODEL_CARD.md`, `AUDIT.md`, `GITHUB_REPOSITORY_AUDIT.md`, `REPOSITORY_GOVERNANCE.md`, the four `FRONTEND_*.md` specifications, `docs/archive/frontend-spec/**`, `.github/workflows/**`, `.gitignore`, `Makefile`, `setup.ps1`, and the legacy frontend source/tests.

### 3.2 Safe executions

| Check | Command | Result | Label |
|---|---|---|---|
| Backend suite before removal | `venv\Scripts\python.exe -m pytest -q` | 242 passed, 3 warnings, 38.42s | **VERIFIED** |
| Backend suite after removal | same | 242 passed, 3 warnings, 25.46s | **VERIFIED** |
| Backend collection | `pytest --collect-only -q` | 242 tests collected | **VERIFIED** |
| Frontend suite (pre-removal) | `npx vitest run` | 21 files, 513 tests passed, 65.65s | **VERIFIED** |
| Frontend typecheck (pre-removal) | `npx tsc --noEmit -p tsconfig.app.json` | exit 0 | **VERIFIED** |
| Frontend lint (pre-removal) | `npx eslint . --max-warnings=0` | exit 0 | **VERIFIED** |
| Live API | uvicorn on 8123/8124 + `requests` | `/health`, `/model`, `/openapi.json`, `/predict` 200; range violation 422 | **VERIFIED** |
| Model artifact replay | load `tabular_model.joblib`, evaluate held-out split | exact match to `tabular_metrics.json` | **VERIFIED** |

`fastapi.testclient.TestClient` could not be used because installing it requires `httpx2`, which is not in either requirements file. The live-server smoke test was used instead. That gap is itself a finding.

### 3.3 Reproduced model metrics

From `saved_models/tabular_metrics.json` and an independent replay:

| Metric | Value |
|---|---|
| Model | `RandomForestClassifier` (100 trees, `max_depth=3`) |
| Accuracy | 0.9750 |
| Precision | 0.9615 |
| Recall | 1.0000 |
| Specificity | 0.9333 |
| F1 | 0.9804 |
| AUC-ROC | 0.9993 |
| Brier score | 0.0214 |
| Confusion matrix | `[[28, 2], [0, 50]]` |
| Train / test rows | 320 / 80 |
| Features | 24 |
| Test-set prevalence | 50 CKD / 30 non-CKD |

**VERIFIED** that these are the numbers the saved artifact produces on the current split. **NOT VERIFIED** that they generalize beyond the UCI sample.

---

## 4. Scorecard — 15 areas

Scores are 1–10, where 10 is production/research excellence and 5 is "credible prototype". "Blocking" states what the gap blocks, not whether the gap is acceptable for a prototype.

| # | Area | Score | Evidence | Severity | Fix | Blocking |
|---|---|---|---|---|---|---|
| 1 | Architecture | **6** | Clear `api → services → data/models/explain` layering; config single source; but no persistence, no auth, stale CORS, research modules disconnected | Medium | Add explicit deployment boundary, config-driven CORS, contract tests, and a data/consent boundary before any public use | Clinical use; not research runs |
| 2 | Backend | **6** | Four working endpoints, Pydantic bounds, service-level schema verification, SHA-256 artifact metadata; but zero API tests and all-null → HIGH | High | Minimum-evidence guard, API tests, auth/rate limits, structured logging | Any deployment |
| 3 | Frontend | **0 current** (7 pre-removal) | No frontend ships. The removed app had 513 tests, strict TS, a11y tests, contract guards | Medium | Build the proposed thin frontend only after backend safety gates | Patient-facing use |
| 4 | ML methodology | **5** | Leak-free preprocessing, 5-fold candidate selection, recall-oriented tuning, Wilson CIs, Brier, threshold sweep; but one 80-row split, no nested CV, no calibration, no external validation | High | External validation, calibration, repeated/nested CV, subgroup analysis | Scientific claims |
| 5 | Dataset quality | **3** | 400 UCI rows, public and committed; no Ethiopian data; imaging labels are kidney CT classes, not CKD; text is synthetic | High | Acquire St. Paul's data under governance; document provenance and license; stop treating CT classes as CKD evidence | Clinical relevance |
| 6 | XAI | **6** | Correct explainer dispatch, sign-fidelity tests, top-3 drivers, plain-language mapping; but no faithfulness evaluation, no global explanations, imputed features can dominate | Medium | Add faithfulness checks, global summaries, and "explanation built on imputed inputs" warnings | Trustworthy patient explanation |
| 7 | Imaging | **3** | ResNet-18 pipeline exists, class-imbalance fix documented; 83.9% is provisional, dataset is not CKD, 8-epoch current default differs from README's "3 epochs" | High | Replace with a CKD-relevant imaging source or remove the claim; re-run and version results | Multimodal claims |
| 8 | Text | **1** | Synthetic notes, TF-IDF, 3 tests; no real clinical text, no de-identification, no language model | High | Remove from clinical narrative; if pursued, use governed real notes and Amharic handling | Multimodal claims |
| 9 | Multimodal | **2** | Fusion is 88.75% and loses to tabular baseline; synthetic pairing means the result tests plumbing, not clinical fusion | High | Do not present as evidence of multimodal benefit; rebuild only with paired real data | Research claims |
| 10 | Federated | **3** | Flower FedAvg simulation, 3 clients, 10 rounds, 98.75% vs 100% centralized; no DP, secure aggregation, heterogeneity, or real sites; hardcoded `C:\Temp` | Medium | Document as simulation, remove hardcoded path, add DP/secure-agg experiments only as research | Federated claims |
| 11 | Security & privacy | **3** | Path leak fixed; no PII persistence; but no auth, no rate limiting, no request-size limits, no security headers, no audit log, no PHI policy | Critical for deployment | Auth for clinician mode, rate/size limits, logging policy, threat model, HTTPS/CSP | Any real patient use |
| 12 | Testing & reproducibility | **7** | 242 backend tests, CI, pinned exact versions, seed 42, provenance JSONL, model-card generation; but no API tests, artifacts gitignored, imaging not reproducible, docs drift | Medium | API contract tests, artifact checksums/registry, CI job that builds a model from scratch, doc checks | Clean-checkout deployment |
| 13 | Research novelty | **3** | Integration of explainability + federated + multimodal is engineering, not a new method; UCI is saturated; no novel evaluation | High | Define a falsifiable contribution (e.g., calibration/fairness under distribution shift in Ethiopian data) | Publication claims |
| 14 | Clinical relevance | **3** | Screening concept is relevant; no Ethiopian validation, no clinician review, no workflow integration, no prospective study, empty input returns HIGH | Critical | Local data, clinical advisory review, prospective silent evaluation, workflow study | Clinical use |
| 15 | Maturity | **4** | Research prototype with good docs/tests; no deployment, monitoring, auth, versioned model registry, or support process | Medium | Harden, deploy behind controls, monitor drift, define rollback | Production |

**Mean:** 55/15 = **3.7/10** current state. Pre-removal with frontend at 7: 62/15 = **4.1/10**.

---

## 5. Findings

### P0 — must fix before any real patient use

#### P0-1 — All-null assessment produces a HIGH-risk verdict
**Evidence (VERIFIED):** `POST /predict` with all fields `null` → `prediction="ckd"`, `ckd_score=0.7364311275557428`, `risk_band="HIGH"`, `imputation_count=24`. One real field (`age=40`) still produces HIGH with 23 imputations.
**Why it matters:** A patient or clinician can receive a confident-looking high-risk result built entirely from population averages. The `imputation_count` field is honest but not protective.
**Fix:** Refuse to score below a minimum evidence threshold (for example, require the core renal panel), return `insufficient_data`, and never emit a band when imputation exceeds a documented fraction. Add tests for 0/24, 1/24, and half-missing rows.
**Blocking:** any deployment, any patient-facing UI, any clinical claim.

#### P0-2 — No authentication or authorization on a health endpoint
**Evidence (VERIFIED):** no auth dependency in `api/`; CORS allows localhost only, but the server itself is open.
**Why it matters:** If deployed beyond localhost, anyone who can reach the port can submit assessments and read model metadata. There is no tenant, role, or audit boundary.
**Fix:** Define the deployment mode. Patient-only kiosk mode needs network isolation and rate limits; clinician mode needs OIDC/session auth and audit logging. Do not expose the current app publicly.

#### P0-3 — No external or Ethiopian validation
**Evidence (VERIFIED):** `datasets.py` registers an `ethiopian` spec with an empty `column_map`; no Ethiopian rows exist; README says the request is pending.
**Why it matters:** The project's own framing is Ethiopian CKD screening. Every reported metric is UCI, a different population and era. Clinical relevance is **NOT VERIFIED**.

#### P0-4 — API has no automated tests and its test client is unavailable
**Evidence (VERIFIED):** `tests/` contains no API tests; `TestClient` raises because `httpx2` is missing; requirements omit it. The 242 tests cover data/model/SHAP/agent/federated, not the HTTP contract.
**Why it matters:** The frontend was the only consumer with contract tests, and it was removed. A response-schema change can now ship silently.
**Fix:** Add `httpx`/`httpx2` as a test dependency, test all four endpoints, validation failures, and the all-null case. Keep tests independent of `saved_models/` by building a tiny fixture model.

### P1 — high priority

| ID | Finding | Evidence | Impact | Fix |
|---|---|---|---|---|
| P1-1 | `p_ckd` is uncalibrated | `tabular_model.py` documents tree-vote fraction; Brier 0.0214 is measured but calibration is not | Score and band can be read as probabilities | Calibrate on a validation split or label the score explicitly as a vote fraction everywhere |
| P1-2 | 80-row test set, single split | `n_test=80`, CI widths 4–20 points | One patient moves accuracy 1.25 points; model comparison is underpowered | Repeated nested CV, external test set, report uncertainty |
| P1-3 | Imaging claim is not CKD | CT classes are Cyst/Normal/Stone/Tumor; 83.9% provisional; current script uses 8 epochs while README says 3 | Misleading multimodal narrative | Re-scope imaging as a separate kidney-abnormality experiment; re-run and version |
| P1-4 | Text modality is synthetic | `generate_synthetic_notes`, TF-IDF, 3 tests | No clinical text evidence | Remove from clinical claims; pursue only with governed real notes |
| P1-5 | Fusion is a negative result | 88.75% vs 97.5% tabular; synthetic pairing | No multimodal benefit demonstrated | Keep as a documented negative result; do not market fusion |
| P1-6 | Federated is a local simulation | 3 clients, one machine, `C:\Temp` spill path | Not evidence of multi-site utility | Label SIMULATION; remove hardcoded path; add DP/secure-agg research only |
| P1-7 | Clean checkout cannot serve the API | `saved_models/*` is gitignored; API needs model, preprocessor, SHAP background | Reproducibility gap | Add a bootstrap script that trains artifacts, or a checksummed model release |
| P1-8 | No model registry/version pin | `/model` exposes SHA-256, but there is no manifest tying metrics, preprocessing, and code revision | Rollback and audit are manual | Add a model manifest with code commit, data hash, metrics hash, artifact hashes |
| P1-9 | Documentation drift | README said 134 and 242 tests in different places; imaging epochs 3 vs 8; frontend docs claimed 181 then 513 tests | Erodes trust | Make docs generated/checked where possible; fix current live docs |
| P1-10 | No fairness/subgroup analysis | No sex/age/ethnicity subgroup metrics | Unknown harm | Add subgroup reporting on any dataset that carries those fields |
| P1-11 | No observability | No structured logs, request IDs, metrics, or drift monitoring | Failures are invisible | Add request logging with no PHI, latency/error metrics, and drift checks |
| P1-12 | Duplicate CT dataset copies | `data/raw/kidney_ct/` and `kidney_ct_flat/`, ~12,446 images each | Disk bloat, confusion about source | Keep one canonical layout with a documented manifest |

### P2 — maintainability and hygiene

- `config.RISK_BAND_BOUNDS = (0.35, 0.65)` is a judgement call, not a fitted threshold; it is documented but not validated.
- CORS is hardcoded to `localhost:5173`, the removed frontend's port.
- `src/federated/server.py` hardcodes a Windows spilling path and `ray.init(num_cpus=2)`.
- `.kiro/` remains ignored machine state; harmless but tool-specific.
- Many stale feature branches exist; they were not touched.
- `AUDIT.md` and `GITHUB_REPOSITORY_AUDIT.md` are historical and now contain references to the removed frontend. They were intentionally not rewritten.
- The repository has no `LICENSE` check in CI; `License.txt` exists but the README says MIT.
- The batch endpoint has no explicit upload-size limit in application code.

---

## 6. Risk register

| Risk | Likelihood | Impact | Mitigation | Owner |
|---|---|---|---|---|
| Empty/partial input yields HIGH and is mistaken for evidence | High | Severe | P0-1 minimum-evidence guard; UI must block | Backend |
| Model is deployed on UCI and assumed to work in Ethiopia | Medium | Severe | External validation; label all claims | Research lead |
| Uncalibrated score read as probability | High | High | Calibration or explicit vote-fraction wording | ML |
| API exposed without auth | Medium | Severe | Network isolation + auth before exposure | Platform |
| Model artifacts drift from metrics/docs | Medium | High | Manifest + CI regeneration + checksums | ML engineering |
| Imaging/fusion claims leak into public material | Medium | High | Keep PROVISIONAL labels; remove from summaries | Communications |
| Patient data committed accidentally | Low | Severe | `.gitignore`, secret scanning, data governance | All |
| Removal of frontend breaks an undocumented consumer | Low | Medium | Search found no backend/test/script references; API smoke passed | Engineering |

---

## 7. Frontend removal summary

**VERIFIED**
- Removed: `ckd-frontend/` (135 tracked files, 921,980 bytes; 238.1 MB including ignored dependencies), `.github/workflows/frontend.yml`, root `node_modules/.vite/`, frontend-specific `.gitignore` rules.
- Archived, not deleted: four `FRONTEND_*.md` documents moved to `docs/archive/frontend-v1/`.
- Updated: `README.md`, `REPOSITORY_GOVERNANCE.md`, `.github/pull_request_template.md`, two stale source comments.
- Preserved: all backend code, ML code, tests, datasets, model artifacts, API contracts, research documents, historical audits, and Git history.
- Post-removal backend tests: **242 passed**.
- No force-push, no history rewrite. Work is on `chore/remove-legacy-frontend`.

Full evidence: [FRONTEND_REMOVAL_REPORT.md](FRONTEND_REMOVAL_REPORT.md).

---

## 8. What is genuinely good

This section is deliberately not a consolation prize; these are the reasons the project is worth continuing.

1. **The leakage bug was found and fixed, and the old numbers were retracted.** That is rare and valuable.
2. **The SHAP sign bug was found and regression-tested.** Explanations that say the opposite of the truth are worse than no explanation.
3. **The model card is generated from metrics**, not hand-copied.
4. **Wilson intervals, Brier score, and a threshold sweep** are present at a sample size where most projects report a single accuracy.
5. **The DFA questionnaire is formally specified and tested** (totality, determinism, reachability, termination).
6. **The frontend had unusually strong contract and path-redaction tests**; its patterns are worth carrying forward.
7. **The documentation distinguishes verified, provisional, simulated, and planned work.** That discipline is the project's real differentiator.

---

## 9. Stop condition

This audit stops here. It does not build a replacement frontend, does not fix P0-1, does not acquire Ethiopian data, and does not change model methodology. The forward-looking documents are:

- [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md)
- [PROPOSED_ARCHITECTURE.md](PROPOSED_ARCHITECTURE.md)
- [FEATURE_RECOMMENDATIONS.md](FEATURE_RECOMMENDATIONS.md)
- [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md)
- [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md)
- [RESEARCH_AND_METHODOLOGY_REVIEW.md](RESEARCH_AND_METHODOLOGY_REVIEW.md)
- [FRONTEND_REMOVAL_REPORT.md](FRONTEND_REMOVAL_REPORT.md)
