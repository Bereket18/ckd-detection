# Deep Inspection Report — EthioCKD-Agent

**Report date:** 2026-11-29
**Repository:** `C:\Users\berek\Desktop\ckd-federated-agent\ckd-detection`
**Commit inspected:** `c23a1f0` (`chore/remove-legacy-frontend`), based on `main` `3ae6c3c` / tag `v1.0.0`
**Mode:** read-only inspection. This file is the only file written.
**Scope:** 90 tracked files, 242-test suite, live API smoke test, artifact replay, static audit of ML/XAI/federated/agent/security claims.

---

## 0. Project understanding (10 lines)

1. EthioCKD-Agent is a Python CKD risk-screening research project, not a deployed clinical product.
2. Its only real evidence base is the public UCI CKD dataset: 400 rows, 24 features, 250 CKD / 150 not-CKD.
3. The live tabular path is a random forest trained on a leak-free 320/80 stratified split.
4. The FastAPI service uses `ClinicalPredictionService`; the Rich CLI and `scripts/predict.py` load the artifacts and predict directly, bypassing that service but now applying the same shared `EvidencePolicy` before inference.
5. SHAP supplies per-prediction feature attributions; the sign logic is tested, faithfulness is not.
6. "Federated learning" is a local Flower FedAvg simulation over three partitions on one machine.
7. "Multimodal" is a ResNet-18 CT classifier plus synthetic tabular-image pairing; the CT labels are cyst/normal/stone/tumor, not CKD.
8. The Ethiopian clinical claim is aspirational: no Ethiopian data is present; a data request to St. Paul's is documented.
9. The documentation is unusually candid about leakage, negative results, and verification labels.
10. The most dangerous behavior is that an all-null request returns `ckd`, score `0.736`, band `HIGH`.

---

## 0.1 Files not read, and why

The inspection read the live code, tests, scripts, API, configuration, and the current-state documents. The following tracked files were not read in full. Nothing in this list is hidden because it contradicts a finding; each omission has a stated reason.

| File(s) | Reason not read |
|---|---|
| `AUDIT.md` (1,327 lines) | Read headings and the prior audit summary only. It is explicitly a historical change log; the current behavior was re-derived from code and execution. |
| `CURRENT_ARCHITECTURE.md` | Not read. Architecture was re-derived from imports and runtime behavior to avoid repeating a document that may itself be stale. |
| `FRONTEND_REMOVAL_REPORT.md` | Not read. Removal was verified directly with `git log`, `git ls-files`, and the post-removal test run. |
| `GITHUB_REPOSITORY_AUDIT.md` (504 lines) | Not read. Historical repository audit; current repository state was checked directly. |
| `RESEARCH_AND_METHODOLOGY_REVIEW.md` | Not read in this pass. Its conclusions are summarized in the prior audit record; methodology was checked against code and metrics. |
| `FEATURE_RECOMMENDATIONS.md` lines 121–330 | Read the first 120 lines (tier map, top five, Tier 1). The remainder is planned feature detail, not current behavior. |
| `notebooks/01_eda.ipynb` (162 KB) | Not read or executed. Exploratory notebook, not imported by production code or tests. |
| `notebooks/class_balance.png`, `notebooks/feature_distributions.png` | Not viewed. EDA output images, not evidence of production behavior. |
| `docs/archive/frontend-spec/README.md`, `design.md`, `requirements.md`, `tasks.md` | Not read. Archived specifications for the removed frontend. |
| `docs/archive/frontend-v1/FRONTEND_ARCHITECTURE.md`, `FRONTEND_PLAN.md`, `FRONTEND_REQUIREMENTS_RECONCILIATION.md`, `FRONTEND_TEST_PLAN.md`, `README.md` | Not read. Archived documentation for removed code; no current import path. |
| `data/raw/uci_ckd.csv` | Not read line-by-line. Loaded programmatically by the pipeline and tests; row/class counts were verified through the loader. |
| `data/processed/.gitkeep`, `data/raw/.gitkeep`, `saved_models/.gitkeep` | Empty placeholders. |
| `api/__init__.py`, `api/routes/__init__.py`, `src/__init__.py`, `src/agent/__init__.py`, `src/data/__init__.py`, `src/explain/__init__.py`, `src/federated/__init__.py`, `src/models/__init__.py`, `tests/__init__.py` | Zero-byte package markers. |
| `src/services/__init__.py` (325 bytes) | Not read. Package export shim; the service module itself was read. |
| `License.txt` | Read the first 12 lines (MIT header). The remainder was not read; the header identifies the standard MIT grant. |

Partially read (only the stated part): `README.md` (claims, results, limitations, structure, and commands; not every prose line), `FEATURE_RECOMMENDATIONS.md` (lines 1–120; lines 121–330 not read), `License.txt` (MIT header only). Read in full: `MODEL_CARD.md`, `PROJECT_AUDIT.md`, `TECHNICAL_DEBT.md`, `DEVELOPMENT_ROADMAP.md`, `PROPOSED_ARCHITECTURE.md`, `REPOSITORY_GOVERNANCE.md`, `requirements-advanced.txt`, `.github/workflows/tests.yml`, `.github/pull_request_template.md`, `Makefile`, `setup.ps1`.

---

## 1. Executive verdict

| Readiness dimension | Score | What the score means |
|---|---:|---|
| **Demo readiness** | **7 / 10** | The API, CLI, tests, and tabular metrics all run today. A live demo is possible in minutes, but the all-null `HIGH` result is a demo landmine. |
| **Engineering readiness** | **5 / 10** | Good module boundaries, a real test suite, CI, and pinned direct dependencies. Missing: HTTP contract tests, a reproducible artifact bootstrap, a container, observability, and branch hygiene. |
| **Clinical / research readiness** | **2 / 10** | UCI-only evidence, an 80-row test set, no external validation, an uncalibrated score, simulated federation, and synthetic multimodal pairing. This is not evidence for Ethiopian clinical use. |

The repository is a strong engineering portfolio and a weak clinical system. The gap between what the documentation claims and what the code does is unusually small; the gap between what the code does and what a clinician could safely use is large.

The single most important defect was not a modeling weakness. It was that `POST /predict` with an empty body returned `prediction="ckd"`, `ckd_score=0.7364311275557428`, `risk_band="HIGH"`, and `imputation_count=24`: a confident false result produced from no patient evidence. It was reproduced during this inspection. **As of 2026-12-02 the API, CSV CLI, and interactive agent all apply `EvidencePolicy` before inference** — empty/core-incomplete rows abstain; low-evidence rows are capped. See `docs/adr/0001-evidence-policy.md`. The policy remains provisional pending clinician review.

The project's honesty is its best feature. Its honesty is also what makes the remaining gaps easy to see: the README correctly labels the federated and multimodal results as simulations/provisional, and the model card correctly says the score is not a calibrated probability. The problem was that the live API returned a band that a reader would interpret as risk; the API now refuses when the evidence is too thin.

---

## 2. What actually works

Evidence is from execution in this inspection unless marked otherwise.

| Capability | Evidence |
|---|---|
| Full test suite passes | `venv\Scripts\python.exe -m pytest -q` → **242 passed, 3 warnings in 83.96s**. |
| Tabular metrics replay exactly | Loaded `saved_models/tabular_model.joblib`, re-ran `tabular_model.evaluate` on the same split: accuracy `0.975`, precision `0.9615384615`, recall `1.0`, specificity `0.9333333333`, F1 `0.9803921569`, AUC `0.9993333333`, Brier `0.0213930401`; deltas vs `tabular_metrics.json` are all `0.0`. Confusion matrix `[[28, 2], [0, 50]]`, `n_test=80`. |
| Leak-free preprocessing | `src/data/preprocess.py` fits imputer/scaler on the training split only; `tests/test_preprocess.py::test_preprocessor_is_fit_on_train_split_only` is the regression guard. |
| Target cleaning is real | Raw UCI labels are `{'ckd': 248, 'notckd': 150, 'ckd\t': 2}`; the cleaning path normalizes the two tab-suffixed labels, yielding the 250/150 split used in training. |
| Model selection is real | `src/models/tabular_model.py` compares logistic regression, random forest, and XGBoost by 5-fold CV, then tunes the winner with `GridSearchCV` scoring recall. The saved model is `RandomForestClassifier(max_depth=3, n_estimators=100, random_state=42)`. |
| Worse models are refused | `config.MIN_ACCEPTABLE_RECALL = 0.90`; `scripts/train_baseline.py` does not overwrite the live bundle when recall falls below the gate. |
| SHAP sign correctness is tested | `tests/test_shap_utils.py` checks that a feature that pushed toward CKD is never described as pushing away. The sign logic lives in `src/explain/shap_utils.py:47-65` and `146-164`. |
| DFA properties are tested | `tests/test_dialogue_fsm.py` asserts totality, determinism, reachability, and termination for the questionnaire automaton. |
| Agent safety surface is small | No LLM, no network call, and no free-text interpretation in the consultation path; the questionnaire is a deterministic automaton. |
| Dataset ingestion is real | `src/data/datasets.py` plus `tests/test_datasets.py` exercise renamed headers, value maps, target maps, and schema-mismatch refusal on a non-UCI CSV. |
| Model card cannot silently go stale | `scripts/make_model_card.py --check` exits non-zero on a stale card; `tests/test_model_card.py` covers the guard. |
| API serves | `/health`, `/model`, `/openapi.json`, and `/predict` return 200 in a live smoke test; an out-of-range value returns 422. |
| Batch scoring exists | `POST /predict/batch` accepts JSON rows or CSV upload (`api/routes/assessment.py:33-59`). |
| Honest labeling | README distinguishes VERIFIED, PROVISIONAL, SIMULATION; the fusion result is reported as a negative result, not buried. |

What does **not** work, despite being implied by the project name: real federated deployment, real multimodal patient pairing, Ethiopian validation, calibrated probabilities, authenticated clinical use, and HTTP contract tests.

---

## 3. Architecture

### 3.1 Layered architecture

```mermaid
flowchart TB
    subgraph UX["Interaction"]
        CLI["Rich CLI<br/>src/agent/chatbot.py"]
        HTTP["FastAPI<br/>api/main.py"]
        BATCH["Batch CSV/JSON<br/>/predict/batch"]
    end

    subgraph APP["Application"]
        SVC["ClinicalPredictionService<br/>src/services/clinical_prediction.py"]
        SCHEMA["Pydantic schemas<br/>api/schemas.py"]
    end

    subgraph ML["ML / XAI"]
        PRE["TabularPreprocessor<br/>src/data/preprocess.py"]
        MODEL["RandomForest<br/>src/models/tabular_model.py"]
        SHAP["SHAP explainer<br/>src/explain/shap_utils.py"]
    end

    subgraph ART["Artifacts"]
        JM["tabular_model.joblib"]
        JP["tabular_preprocessor.joblib"]
        JB["shap_background.joblib"]
        MJ["tabular_metrics.json"]
    end

    subgraph DATA["Data"]
        UCI["UCI CKD CSV<br/>400 rows"]
    end

    CLI -.->|"direct load, no service"| PRE
    HTTP --> SCHEMA --> SVC
    BATCH --> SVC
    SVC --> PRE --> MODEL
    SVC --> SHAP
    MODEL --> JM
    PRE --> JP
    SHAP --> JB
    MODEL --> MJ
    UCI --> PRE
```

ASCII fallback:

```text
CLI ──────────────> direct joblib load ─> preprocessor ─> RandomForest + SHAP
HTTP ─┐
Batch ─┴─> Pydantic validation ─> ClinicalPredictionService
                                     ├─> TabularPreprocessor ─> RandomForest
                                     ├─> SHAP explainer
                                     └─> artifacts (joblib/json)
                                              ▲
                                         UCI CSV
```

### 3.2 Training pipeline

```mermaid
flowchart LR
    A["UCI CSV<br/>400 rows"] --> B["load_tabular<br/>clean + encode"]
    B --> C["stratified split<br/>320 train / 80 test"]
    C --> D["fit preprocessor<br/>on train only"]
    D --> E["candidate models<br/>LR / RF / XGB"]
    E --> F["5-fold CV<br/>select by accuracy"]
    F --> G["GridSearchCV<br/>scoring = recall"]
    G --> H["evaluate on test<br/>metrics + Wilson CIs"]
    H --> I{"recall >= 0.90?"}
    I -->|yes| J["save bundle<br/>model + preprocessor + background"]
    I -->|no| K["append rejected run<br/>to metrics_history.jsonl"]
    J --> L["generate MODEL_CARD.md"]
```

ASCII fallback:

```text
UCI CSV -> clean/encode -> 320/80 split -> fit preprocessor (train only)
        -> LR/RF/XGB -> 5-fold CV -> GridSearchCV(recall)
        -> test metrics + Wilson CI -> recall gate -> save bundle -> model card
```

### 3.3 Inference pipeline

```mermaid
flowchart TD
    A["Request<br/>JSON or CSV"] --> B["Pydantic validation<br/>ranges + literals"]
    B --> C["ClinicalPredictionService._prepare"]
    C --> D{"All 24 fields present?"}
    D -->|no| E["impute missing values<br/>from training population"]
    D -->|yes| F["transform with fitted preprocessor"]
    E --> F
    F --> G["model.predict_proba"]
    G --> H["risk_band<br/>LOW <= 0.35, HIGH >= 0.65"]
    G --> I["SHAP top drivers"]
    H --> J["PredictionResponse<br/>ckd_score + band + disclaimer"]
    I --> J
```

ASCII fallback:

```text
request -> validate -> _prepare -> impute missing -> transform -> predict_proba
        -> risk_band + SHAP -> response (score, band, drivers, disclaimer)
```

**The defect is in this path.** There is no `EvidencePolicy` between validation and `_prepare`. `_prepare` treats an all-`None` row as 24 missing values and imputes all of them. The model then returns a high vote fraction, and `risk_band` maps it to `HIGH`. The response includes `imputation_count=24`, so the information needed to refuse is already computed; it is simply not acted on.

### 3.4 Module dependency map

```mermaid
flowchart LR
    API["api/*"] --> SVC["src/services"]
    CLI["src/agent/chatbot"] --> FSM["src/agent/dialogue_fsm"]
    CLI --> DATA["src/data"]
    CLI --> MODELS["src/models"]
    CLI --> XAI["src/explain"]
    SVC --> DATA
    SVC --> MODELS["src/models"]
    SVC --> XAI
    SCRIPTS["scripts/*"] --> DATA
    SCRIPTS --> MODELS
    SCRIPTS --> XAI
    FED["src/federated"] --> MODELS
    IMG["src/models/imaging_model"] --> DATA
    FUS["src/models/fusion_model"] --> MODELS
    FUS --> IMG
    TXT["src/models/text_model"] --> DATA
```

ASCII fallback:

```text
api ──> services ──> data, models, explain
agent/chatbot ──> data, models, explain, dialogue_fsm   (no services import)
scripts/predict ──> data, models, explain               (no services import)
scripts/train_* ──> data, models, explain, federated
federated ──> models
fusion_model ──> imaging_model, tabular_model, text_model
```

There is no circular import in the live tabular path. The research modules are loosely coupled and are not imported by `api/`.

### 3.5 Artifacts

| Artifact | Produced by | Tracked in git? | Used by |
|---|---|---|---|
| `saved_models/tabular_model.joblib` | `scripts/train_baseline.py` | No (`saved_models/*` ignored; only `.gitkeep`) | API, CLI, batch |
| `saved_models/tabular_preprocessor.joblib` | `scripts/train_baseline.py` | No | API, CLI, batch |
| `saved_models/shap_background.joblib` | `scripts/train_baseline.py` | No | SHAP |
| `saved_models/tabular_metrics.json` | `scripts/train_baseline.py` | No | model card, README numbers |
| `saved_models/metrics_history.jsonl` | every training run | No | audit trail |
| `saved_models/imaging_model.pt` | `scripts/train_imaging.py` | No | fusion research |
| `saved_models/fusion_model.pt` | `scripts/train_fusion.py` | No | fusion research |
| `data/raw/uci_ckd.csv` | committed | **Yes** | training, tests |

The artifact situation is the main reproducibility gap: a clean checkout has code and the UCI CSV, but no model bundle. The API cannot serve until training is run. That is documented, but it means "clone and run" is a multi-step training operation, not a deployable artifact.

---

## 4. Claims verification table

| Claim | Where it appears | Evidence | Verdict |
|---|---|---|---|
| "242 tests" | `README.md:233`, `README.md:315` | `pytest -q` → 242 passed, 3 warnings, 83.96s | **VERIFIED** |
| Tabular accuracy 97.50% | `README.md:33`, `MODEL_CARD.md` | Artifact replay: `0.975`; saved JSON `0.975` | **VERIFIED** |
| 100% recall, 0 false negatives in 50 CKD cases | `README.md:33` | Confusion matrix `[[28, 2], [0, 50]]` | **VERIFIED** |
| 93.33% specificity | `README.md:33` | `28/30 = 0.9333` | **VERIFIED** |
| Leakage bug fixed | `README.md:39`, `AUDIT.md` P0-3 | Preprocessor fit on train only; regression test present | **VERIFIED** |
| Federated 98.75% vs 100% centralized | `README.md:34` | No saved federated metrics artifact; script is a local 3-client Flower simulation; hardcoded `C:\Temp` at `src/federated/server.py:154` | **UNVERIFIED / SIMULATION** — plausible but not reproduced in this inspection |
| Federated comparison is model-for-model | `README.md:192`, `AUDIT.md` P1-9 | Script compares same logistic regression; prior audit records the correction | **PARTIALLY VERIFIED** — code intent matches, no saved run output |
| Imaging 83.9% | `README.md:36`, `README.md:200` | No imaging metrics JSON; `scripts/train_imaging.py:28` defaults to 8 epochs; model `.pt` exists but was not re-evaluated | **UNVERIFIED / PROVISIONAL** |
| Multimodal fusion 88.75% | `README.md:37`, `README.md:201` | No fusion metrics artifact; pairing is synthetic by design (`src/data/pair_modalities.py:7-9`) | **UNVERIFIED / PROVISIONAL** |
| "Explainable" | project title, README | SHAP implemented; sign tests exist; no deletion/insertion faithfulness test | **PARTIAL** — explanations are generated and sign-correct, not faithfulness-validated |
| "Federated multimodal learning" | project title | Federation is simulated on one machine; modalities are not paired per patient | **SIMULATION** |
| Ethiopian / St. Paul's use | README, `data/README.md` | No Ethiopian data in repo; `DatasetSpec` for Ethiopian has an empty, unverified `column_map`; request documented | **NOT VERIFIED** |
| "End-to-end system" | README | CLI + API + batch + training + tests; no frontend | **PARTIAL** — backend end-to-end, not patient end-to-end |
| API returns a calibrated probability | implied by `ckd_score` + band | `DISCLAIMER` says "not a calibrated probability"; score is tree-vote fraction | **CONTRADICTORY PRESENTATION** — caveat exists, field name still implies probability |
| "No web UI ships" | `README.md:9` | No frontend directory; archived docs only | **VERIFIED** |
| CI runs the suite | `.github/workflows/tests.yml` | Workflow exists, Python 3.11, installs both requirements; not executed here | **CONFIGURED, NOT RUN IN THIS INSPECTION** |

---

## 5. Findings, severity-sorted

Severity: **Critical** = patient harm or unsafe deployment; **High** = blocks credible use; **Medium** = slows delivery or erodes trust; **Low** = hygiene.

| ID | Severity | Finding | Evidence | Status |
|---|---|---|---|---|
| C1 | Critical | All-null input returned `ckd`, `ckd_score=0.736`, `risk_band=HIGH`, `imputation_count=24`. | Historical live call; `src/services/clinical_prediction.py`; current paths covered by `tests/test_api_contract.py`, `tests/test_predict.py`, and `tests/test_chatbot.py` | **FIXED (API, service, CLI, agent) 2026-12-02** — empty/core-incomplete inputs abstain; low evidence caps HIGH |
| C2 | Critical | API has no authentication or authorization; `/predict` and `/predict/batch` are open to any caller. | `api/main.py:7-23`; no auth dependency in `api/dependencies.py`; no middleware | **OPEN** |
| C3 | Critical | The stated Ethiopian clinical use is unsupported by any Ethiopian data; only UCI is present. | `data/README.md`; `src/data/datasets.py` Ethiopian spec empty; no external validation artifact | **OPEN** |
| H1 | High | `ckd_score` is a tree-vote fraction presented beside a HIGH/MODERATE/LOW band; users will read it as probability. | `src/models/tabular_model.py:135-158`; `api/schemas.py:45-46`; `DISCLAIMER` exists but does not rename the field | **OPEN** |
| H2 | High | Zero HTTP contract tests. `fastapi.testclient.TestClient` fails in the venv because neither `httpx` nor `httpx2` is installed. | `tests/` has 12 test modules, none imports `TestClient`; `python -c "from fastapi.testclient import TestClient"` → `ModuleNotFoundError: No module named 'httpx'`; Starlette 1.3.1 wants `httpx2` | **FIXED 2026-12-02** — `httpx2==2.17.0`; `tests/test_api_contract.py` |
| H3 | High | Model artifacts are gitignored; a clean checkout cannot serve the API without a training run. | `.gitignore` ignores `saved_models/*`; only `.gitkeep` tracked | **OPEN** |
| H4 | High | "Federated" is a single-machine simulation; no DP, no secure aggregation, no real sites; hardcoded Windows temp path. | `src/federated/server.py:115-154`; `partition_data` at `client.py:66`; `C:\Temp` at `server.py:154` | **OPEN, SIMULATION** |
| H5 | High | Imaging and fusion numbers are provisional and not reproducible from the current scripts; CT classes are not CKD. | `src/models/imaging_model.py:25-26`; `src/data/pair_modalities.py:7-9`; `scripts/train_imaging.py:28`; no metrics JSON | **OPEN** |
| H6 | High | Evidence rests on an 80-row test set; one patient moves accuracy by 1.25 points. | `tabular_metrics.json`; README states the same; no repeated nested CV | **OPEN** |
| H7 | High | No privacy notice, consent record, retention policy, or audit trail; no statement on payload logging. | No privacy module; `api/main.py` has no logging middleware; `TECHNICAL_DEBT.md` TD-02/TD-08 | **OPEN** |
| H8 | High | SHAP faithfulness is not tested; only sign and explainer/model compatibility are tested. | `tests/test_shap_utils.py`; no deletion/insertion or perturbation test | **OPEN** |
| H9 | High | No fairness or subgroup analysis; UCI has age and comorbidity fields but no reported subgroup metrics. | No fairness module or report; metrics are aggregate only | **OPEN** |
| H10 | High | Batch endpoint has no row limit or body-size limit; a large CSV is parsed in memory. | `api/routes/assessment.py:33-59`; no limit check | **OPEN** |
| H11 | High | CLI and `scripts/predict.py` bypass `ClinicalPredictionService` and duplicate the load/predict path; a safety gate added only to the service will not protect them. | `src/agent/chatbot.py`; `scripts/predict.py` | **FIXED 2026-12-02** — both call the shared `EvidencePolicy` and `cap_risk_band`; regression tests cover the gate |
| M1 | Medium | No Dockerfile, reverse proxy, TLS, readiness/liveness split, or deployment runbook. | Repository has no container files | **OPEN** |
| M2 | Medium | CORS is hardcoded to localhost Vite origins. | `api/main.py:13-16` | **OPEN** |
| M3 | Medium | No rate limiting, request timeout, or body-size limit on `/predict`. | `api/main.py`; `api/routes/assessment.py` | **OPEN** |
| M4 | Medium | No request IDs, structured logs, metrics, or model-version header. | No middleware; `/model` returns metadata only | **OPEN** |
| M5 | Medium | Unmerged branches contain divergent work; `feat/shap-explainability` is 3 commits / 28 files ahead, `my-experimental-feature` has one opaque commit. | `git log main..feat/shap-explainability`; `git diff --stat`; `git log main..my-experimental-feature` | **OPEN** |
| M6 | Medium | No model bundle manifest or artifact hash; metrics, code, and preprocessing are not tied together. | `saved_models/` has no manifest | **OPEN** |
| M7 | Medium | `github.md` is untracked scratch in the working tree. | `git status --short` → `?? github.md` | **OPEN** |
| M8 | Medium | No `run-api` target in `Makefile` or `setup.ps1`; the API start command is only in the README. | `Makefile:17-34`; `setup.ps1` task set | **OPEN** |
| M9 | Medium | Dependency environment has drifted from `requirements.txt`: `httpx==0.28.1` is pinned but not installed; Starlette wants `httpx2`. | `pip list` shows no `httpx`/`httpx2`; `starlette/testclient.py:33-48` | **OPEN, VERIFIED** |
| M10 | Medium | `notebooks/README.md` says `01_eda.ipynb` is "planned" although the notebook exists. | `notebooks/README.md:7-10`; `notebooks/01_eda.ipynb` present | **OPEN** |
| M11 | Medium | Text modality is synthetic notes generated from tabular features; no clinical NLP validation. | `src/models/text_model.py`; `data/README.md:32-35` | **OPEN, SIMULATION** |
| L1 | Low | No coverage gate; the 242 tests give signal but coverage is unmeasured. | `REPOSITORY_GOVERNANCE.md:176` | **OPEN** |
| L2 | Low | No pre-commit hooks or formatting/lint gate. | No `.pre-commit-config.yaml`; CI runs pytest only | **OPEN** |
| L3 | Low | Stale local branches and sprint tags add noise. | `git branch`; tags `sprint-0`…`sprint-6` | **OPEN** |
| L4 | Low | `README.md` is long and duplicates numbers that also live in `MODEL_CARD.md`. | `README.md`; `MODEL_CARD.md` | **OPEN** |
| L5 | Low | No `LICENSE` file for data/model artifacts distinct from code license. | `License.txt` is MIT for code; data is CC BY 4.0 | **OPEN** |
| L6 | Low | `/model` exposes model metadata but not dataset provenance or license; a caller cannot see from the API that the model is UCI-only. | `api/routes/model.py`; provenance is in `MODEL_CARD.md:45-53` | **OPEN** |

### Why the critical findings matter

**C1 — the empty-form HIGH.** This is not a cosmetic validation gap. A patient or clinician can submit nothing and receive a HIGH CKD band. The response even reports `imputation_count=24`, so the system knows it invented every input. Any demo, screenshot, or pilot that uses the current endpoint can produce a confident false result. The fix is small and belongs in the service layer, not the route. Batch inherits it; the CLI and `scripts/predict.py` must be routed through the service or gated separately (H11).

**C2 — open inference.** There is no auth, no rate limit, and no body-size limit. On localhost this is a demo convenience. On any network it is an unauthenticated health-data endpoint. The project has no deployment, so this is not a live breach; it is a blocker to deployment.

**C3 — the Ethiopian claim.** The project name, README framing, and data-sourcing notes point at Ethiopian screening. The only data is UCI, collected elsewhere. The St. Paul's request is documented but no data is present. A UCI-only model cannot support a claim about Ethiopian patients, and the documentation mostly says so. The finding is that the *product framing* still leads with the claim.

### What the findings do not say

They do not say the model is fraudulent. The tabular pipeline is leak-free, the metrics replay exactly, and the documentation discloses the limitations. They say the system is not safe to expose as a screening tool, and its research claims are narrower than its title.

---

## 6. Strengths (maximum 5)

1. **The leakage fix is real and guarded.** `TabularPreprocessor` is fit on the training split only, and `test_preprocessor_is_fit_on_train_split_only` is a specific regression test for the exact bug that inflated earlier metrics. This is the difference between a metrics claim and a metrics claim that can survive a pipeline change.

2. **Metric provenance is unusually disciplined.** `tabular_metrics.json` is the source of truth; `scripts/make_model_card.py --check` fails on a stale card; the README's numbers match the artifact. Most student projects hardcode a number in three places and let it rot.

3. **The test suite tests properties, not just lines.** The DFA tests assert totality, determinism, reachability, and termination. The SHAP tests assert sign fidelity. The dataset tests exercise a non-UCI schema. These are the tests that catch the bugs this project actually had.

4. **The documentation is honest about negative results.** The fusion model underperforms the tabular baseline, and the README says so and diagnoses why. The federated comparison was corrected from a model-for-model mismatch. That is rarer than the code quality.

5. **The serving path is small and the research code is isolated.** `api/` delegates to one `ClinicalPredictionService`; the imaging, fusion, text, and federated modules are not imported by the API. The live tabular path is therefore easy to inspect. The CLI and `scripts/predict.py` do not use that service (see H11), so this is a clean API boundary, not a single shared path.

---

## 7. Top 5 24-hour demo fixes

These are ordered by risk reduction per hour. Each has an acceptance test that can be run before the demo.

1. **Add an evidence gate before inference.**
   - Where: `src/services/clinical_prediction.py`, before `_prepare`/`predict_one`.
   - Behavior: if `imputation_count == len(feature_columns)` or a required core panel is absent, return `status="insufficient_data"`, no `risk_band`, and the missing-field list.
   - Also: route `src/agent/chatbot.py` and `scripts/predict.py` through the same service, or apply the identical gate in all three entry points. The CLI currently loads `joblib` artifacts and predicts directly (`chatbot.py:45-47, 225-295`), so a service-only fix leaves the CLI unsafe.
   - Acceptance: `POST /predict {}` returns no band; `POST /predict {"age": 40}` returns no band; a complete healthy row still returns a band; the CLI with all-unknown answers also refuses to produce a band.

2. **Add HTTP contract tests and fix the test client dependency.**
   - Where: `tests/test_api.py` (new), `requirements.txt` (add `httpx2` or the version Starlette 1.3.1 requires; keep `httpx` only if the fallback is intentional).
   - Behavior: test `/health`, `/model`, `/predict`, `/predict/batch`, 422 on out-of-range, 422/200 on all-null, and CSV upload.
   - Acceptance: `pytest tests/test_api.py` passes in the same venv as the rest of the suite.

3. **Make the score's meaning explicit at the boundary.**
   - Where: `api/schemas.py`, `src/services/clinical_prediction.py`, CLI output.
   - Behavior: rename `ckd_score` to `risk_vote_fraction` (or add `score_semantics="tree_vote_fraction_not_probability"`) and keep the existing disclaimer. Do not show a bare percentage without the caveat.
   - Acceptance: the response and CLI both state the score is not a calibrated probability; no doc calls it a probability.

4. **Make a clean checkout demoable in one command.**
   - Where: `scripts/bootstrap_demo.py` (new) or a documented `make demo` target.
   - Behavior: train the tabular bundle if missing, verify the artifacts, then start the API.
   - Acceptance: delete `saved_models/*.joblib` in a scratch copy, run the command, and reach `/health` and `/predict`.

5. **Stop the demo from presenting research claims as product claims.**
   - Where: `README.md` top section, `/model` response, CLI banner.
   - Behavior: one visible line — "Research prototype. UCI data only. Not validated for Ethiopian patients. Not a diagnosis." Remove or qualify "federated multimodal" in the first screen.
   - Acceptance: a reader who sees only the first screen and one API response cannot mistake the system for a validated clinical tool.

---

## 8. Roadmap: Now / Next / Later

| Horizon | Work | Why | Exit criterion |
|---|---|---|---|
| **Now** (0–2 weeks) | Evidence policy + abstention; API contract tests; `httpx2` dependency fix; score semantics; artifact bootstrap; docs reconciliation. | These are the defects that make a demo unsafe or unrepeatable. | All-null and partial inputs return no band; API tests pass; a clean checkout can serve. |
| **Next** (2–8 weeks) | Calibration or explicit relabeling; model bundle manifest + hash; container + reverse proxy; auth/rate limits/body limits; structured logs and request IDs; fairness/subgroup report; SHAP faithfulness tests. | These turn a working prototype into an operable, inspectable service. | A reviewer can verify the bundle, run the container, and see calibration and subgroup results. |
| **Later** (2–6 months) | External validation on Ethiopian data (if governance permits); real paired multimodal study; federated simulation with DP/secure aggregation/non-IID; clinician workflow; supervised pilot; regulatory/ethics review. | These are the only paths to a defensible clinical claim. | A pre-registered external evaluation is reported with CIs and calibration, and a go/no-go decision is documented. |

**Sequencing rule:** do not build a frontend before the evidence gate and API tests exist. A polished UI would only make the all-null HIGH result easier to demonstrate.

---

## 9. Open questions

1. Is the target user a patient, a community health worker, or a clinician? The answer changes the intake, the language, and the escalation path.
2. What is the clinically required core panel, and who signs off on it? The current 24-feature questionnaire is a dataset schema, not a clinical decision.
3. Will the St. Paul's dataset arrive, under what data-use agreement, and with what ethics approval? Without it, the Ethiopian claim stays aspirational.
4. Is `ckd_score` allowed to be called a probability after calibration, or should it be renamed permanently?
5. What is the deployment target: an offline clinic machine, a single VM, or a cloud service? The security and ops design depends on it.
6. Is this a course/portfolio artifact or a product with a clinical partner? The roadmap's stopping criteria depend on the answer.
7. What false-negative rate is acceptable for a screening aid, and what happens when the model abstains?
8. Should the removed frontend be rebuilt thin, or is CLI + API sufficient for the next phase?
9. Who owns clinical review, incident response, and model promotion?
10. What is the license and attribution plan for the UCI and Kaggle datasets in any distributed artifact?

---

## Appendix A — Inspection coverage by phase

| Phase | What was done | Evidence |
|---|---|---|
| **Phase 0 — Orientation** | Branch/status/tags, tracked file inventory, current docs, removed-frontend state. | `git status`, `git log`, `git ls-files`, `git tag`; 90 tracked files. |
| **Phase 1 — Deep read** | Read API, service, models, preprocessing, SHAP, federated, agent, scripts, tests, config, CI, requirements, current docs. | File reads listed in §0.1; code citations throughout. |
| **Phase 2 — Execution / reproduction** | Ran the full test suite; replayed tabular metrics from the saved model; called the live API; reproduced the all-null result; checked `TestClient` import; inspected branch divergence. Full retraining from scratch was deliberately not run because it writes new artifacts; the saved model was replayed against the same split instead, and the training entry point is covered by `tests/test_train_baseline.py`. | 242 passed / 3 warnings / 83.96s; metric deltas 0.0; `ALL NULL -> ckd, 0.736, HIGH, 24`; `ModuleNotFoundError: httpx`. |
| **Phase 3 — Audit** | ML correctness, federated claims, SHAP faithfulness, agent safety, engineering, testing, security/privacy, docs honesty. | Findings table §5. |
| **Phase 4 — Architecture** | Layered, training, inference, dependency, and artifact diagrams; current vs proposed boundary. | §3; `PROPOSED_ARCHITECTURE.md` read for the target design. |

## Appendix B — Commands run and outputs

```text
venv\Scripts\python.exe -m pytest -q
  -> 242 passed, 3 warnings in 83.96s

venv\Scripts\python.exe -m pytest -q  (first run)
  -> 242 passed, 3 warnings in 30.61s

# artifact replay
loaded model: RandomForestClassifier
n_features_in_: 24
replay metrics: accuracy 0.975, precision 0.9615384615, recall 1.0,
  specificity 0.9333333333, f1 0.9803921569, auc_roc 0.9993333333,
  brier_score 0.0213930401
confusion: [[28, 2], [0, 50]]  n_test: 80
saved vs replay delta: 0.0 for every metric

# all-null path
ALL NULL -> {'prediction': 'ckd', 'ckd_score': 0.7364311275557428,
             'risk_band': 'HIGH', 'imputation_count': 24}

# API test client
from fastapi.testclient import TestClient
  -> ModuleNotFoundError: No module named 'httpx'
  -> Starlette message: install httpx2

# environment
fastapi 0.138.2, starlette 1.3.1, pytest 9.1.1
pip list: no httpx, no httpx2
requirements.txt: httpx==0.28.1

# branch divergence
feat/shap-explainability: 3 commits ahead, 28 files, +5007/-331
my-experimental-feature: 1 commit (1781b9a "Experimental changes without a branch")
git status: ?? github.md
```

---

*End of report. No project files were modified. The only write is this file.*
