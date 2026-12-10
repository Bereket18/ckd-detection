# CURRENT ARCHITECTURE — EthioCKD-Agent

**As of:** 2026-11-28
**Branch:** `chore/remove-legacy-frontend`
**Scope:** what the repository actually contains and runs **now**, after the legacy frontend was removed. This is a current-state document, not a proposal.

**Evidence labels:** VERIFIED (executed or read from the artifact), PROVISIONAL (reported earlier, not re-run), HISTORICAL (past state), SIMULATION (local simulation), PLANNED (not built), NOT VERIFIED (unproven).

---

## 1. One-paragraph description

EthioCKD-Agent is a Python 3.11 research system with three live interfaces: a CLI questionnaire, a FastAPI HTTP service, and batch CSV scoring. All three call the same tabular inference path: canonicalise 24 UCI CKD features, impute and scale with a saved `TabularPreprocessor`, score with a saved random forest, and explain the result with SHAP. Imaging, text, fusion, and federated modules exist in the repository but are **not** part of the live inference path. There is no database, no authentication, no patient-record persistence, no frontend, and no production deployment.

---

## 2. High-level current system

```mermaid
flowchart TB
    subgraph INTERFACES["Interfaces that ship today"]
        CLI["CLI agent<br/>python -m src.agent.chatbot"]
        API["FastAPI<br/>uvicorn api.main:app"]
        BATCH["Batch scorer<br/>scripts/predict.py"]
    end

    subgraph CORE["Live inference core"]
        SVC["ClinicalPredictionService"]
        PREP["TabularPreprocessor<br/>median/mode impute + standardize"]
        MODEL["RandomForestClassifier<br/>100 trees, depth 3"]
        XAI["SHAP explainer<br/>TreeExplainer"]
    end

    subgraph ARTIFACTS["Local artifacts (gitignored)"]
        M1[("tabular_model.joblib")]
        M2[("tabular_preprocessor.joblib")]
        M3[("shap_background.joblib")]
        M4[("tabular_metrics.json")]
    end

    subgraph RESEARCH["Research-only, not loaded by the API"]
        IMG["Imaging<br/>ResNet-18"]
        TXT["Text<br/>TF-IDF synthetic notes"]
        FUS["Fusion<br/>tabular + image + text"]
        FED["Federated<br/>Flower FedAvg simulation"]
    end

    CLI --> SVC
    API --> SVC
    BATCH --> SVC
    SVC --> PREP --> MODEL --> XAI
    M1 -.-> MODEL
    M2 -.-> PREP
    M3 -.-> XAI
    M4 -.-> SVC
    FUS -.-> IMG
    FUS -.-> TXT
    FED -.-> MODEL
```

**VERIFIED:** `api/`, `src/agent/chatbot.py`, and `scripts/predict.py` all route through `ClinicalPredictionService`; the service loads only tabular artifacts.

---

## 3. Repository map (current)

```
config.py                 paths, feature lists, prompts, seed, risk-band bounds, deployment limits
Dockerfile                CPU-only image that builds + verifies the bundle
compose.yaml              loopback, read-only, health-checked local deployment
api/
  main.py                 FastAPI app + CORS policy + observability middleware
  observability.py        request IDs, JSON access logs, latency/request metrics
  security.py             require_role: bearer tokens, roles, audit of decisions
  schemas.py              Pydantic request/response models
  dependencies.py         singleton service dependency
  routes/
    health.py             GET /health, /health/live, /health/ready
    model.py              GET /model
    assessment.py         POST /predict, POST /predict/batch (bounded)
    metrics.py            GET /metrics (Prometheus text)
    privacy.py            GET /privacy (notice facts)
    auth.py               GET /auth/whoami (role probe)
    review.py             POST /review/packet (clinician-gated HTML)
src/
  data/
    datasets.py           DatasetSpec registry (uci, ethiopian placeholder)
    load_tabular.py       UCI loader
    preprocess.py         leak-free encode/split/fit/transform
    load_imaging.py       Kaggle CT loader/split
    pair_modalities.py    synthetic tabular-imaging pairing
  models/
    tabular_model.py      candidates, tuning, evaluation, CIs, risk bands, persistence
    calibration.py        out-of-fold calibrator, one-SE method selection, ECE/reliability
    artifact_manifest.py  bundle hashes, schema, data provenance, verification
    imaging_model.py      ResNet-18 transfer learning
    text_model.py         synthetic notes + TF-IDF
    fusion_model.py       multimodal network
  explain/
    shap_utils.py         explainer dispatch, sign handling, sentences
  federated/
    client.py             Flower client + partitioning
    server.py             FedAvg simulation + participation accounting
    contract.py           versioned hospital-update and aggregate models
    coordinator.py        quorum coordinator + HTTP adapter (in memory)
  agent/
    dialogue_fsm.py       DFA questionnaire specification
    chatbot.py            CLI implementation
  services/
    clinical_prediction.py framework-independent inference service
    metrics.py            dependency-free Prometheus registry
    privacy.py            notice facts served at /privacy
    auth.py               token parsing, roles, constant-time comparison
    audit.py              one JSON audit line per privileged decision
    review_packet.py      escaped HTML packet renderer (no template engine)
scripts/                  train_baseline, bootstrap_artifacts, verify_bundle, predict,
                          train_imaging, train_fusion, train_federated, prepare_data,
                          make_model_card
tests/                    399 pytest tests
saved_models/             local model bundle + metrics (gitignored, present)
data/raw/uci_ckd.csv      committed public dataset (400 rows)
data/raw/kidney_ct*/      local Kaggle images (gitignored)
docs/archive/             historical specifications
```

**VERIFIED** by `git ls-files` and direct inspection.

---

## 4. Backend architecture

### 4.1 Request path

```mermaid
sequenceDiagram
    autonumber
    participant C as Client (CLI / HTTP / CSV)
    participant R as FastAPI route
    participant D as get_service()
    participant S as ClinicalPredictionService
    participant P as TabularPreprocessor
    participant M as RandomForest
    participant E as SHAP explainer

    C->>R: POST /predict (JSON, 24 nullable fields)
    R->>R: Pydantic bounds/enums validation
    R->>D: resolve singleton service
    D-->>R: model + preprocessor + background (+ optional calibrator)
    R->>S: predict_one(payload)
    S->>S: _canonical_frame → require all 24 columns
    S->>P: encoded_feature_frame → transform
    P-->>S: scaled 24-feature row, imputed-field list
    S->>M: predict + predict_proba
    M-->>S: class + raw score
    S->>S: apply calibrator (optional) → displayed score + score_kind
    S->>E: explain row (top 3)
    E-->>S: signed SHAP impacts
    S-->>R: prediction, score, score_kind, band, evidence, drivers, metadata
    R-->>C: PredictionResponse + disclaimer
```

### 4.2 API contract

| Endpoint | Method | Input | Output | Notes |
|---|---|---|---|---|
| `/health` | GET | — | component status, feature count | Verbose artifact status; `degraded` when the bundle cannot load |
| `/health/live` | GET | — | `{"status":"alive"}` | Process liveness only; no dependency call |
| `/health/ready` | GET | — | readiness checks, model version, score kind | Runs one inference **and** SHAP call with a timeout; 503 on failure |
| `/model` | GET | — | name, version (SHA-256 prefix), feature schema, metrics, artifacts, limitations | Excludes artifact filesystem paths |
| `/predict` | POST | `PatientAssessment` JSON | `PredictionResponse` | 24 nullable fields; `extra="forbid"`; range validation |
| `/predict/batch` | POST | JSON array or CSV | `BatchPredictionResponse` | Byte and row limits enforced (413) |
| `/metrics` | GET | — | Prometheus text | Requests, errors, abstentions, latency, model info |
| `/privacy` | GET | — | notice version, date, summary, gaps | Served from the same module the tests read |
| `/auth/whoami` | GET | Bearer token | role and token label | 503 when `CKD_API_TOKENS` is unset |
| `/review/packet` | POST | `PatientAssessment` + Bearer | HTML page | Requires clinician/admin; `no-store`, `noindex` |

**VERIFIED** by API contract tests (`tests/test_api_contract.py`) and live
requests:
- `/health` → 200 with `model=ready`, `preprocessor=ready`, `shap=ready`, `schema_compatible=true`, `feature_count=24`.
- `/model` → 200 with the model name, artifact SHA-256 prefix, 24-feature schema, datasets.
- `/predict` with a core-complete plausible row → 200 with a prediction, score, band and SHAP drivers.
- `/predict` with an out-of-range value such as `age=999` → 422 range error.
- `/predict` with all fields `null` → 200, `status=insufficient_data`, `prediction=null`, `risk_band=null`; the model is not called.
- `/health/ready` → 200 only when a probe inference and SHAP call succeed; otherwise 503.
- `/predict/batch` over the configured byte or row limit → 413.

### 4.3 Service invariants

- The model, preprocessor, and SHAP background must agree on feature count, names, and order. `_verify_schema()` raises if they do not.
- The request must contain **every** feature key. Missing keys raise `ValueError`; explicit `null` is allowed and imputed.
- Malformed non-null values are distinguished from genuine nulls and rejected.
- `/model` exposes SHA-256 hashes but **not** filesystem paths.
- SHAP calls are serialised by a lock because the explainer is not assumed thread-safe.

**VERIFIED** in `src/services/clinical_prediction.py`.

### 4.4 Observability and deployment

- `ObservabilityMiddleware` assigns or validates `X-Request-ID`, writes one JSON access line per request, and records request/error/latency metrics.
- The access log carries the route template, method, status and duration; it never logs the query string, headers or body.
- `/metrics` is a dependency-free Prometheus registry: requests, 5xx errors, abstentions by status, latency buckets, and `ethiockd_model_info{version,score_kind}`.
- Batch input is capped by `CKD_MAX_BATCH_BYTES` (5 MB) and `CKD_MAX_BATCH_ROWS` (5,000); over-limit requests are 413.
- CORS is disabled unless `CKD_CORS_ALLOW_ORIGINS` names origins.
- `Dockerfile` builds a CPU-only, non-root image that trains and verifies the bundle during the build; `compose.yaml` runs it read-only with capabilities dropped and a `/health/ready` health check.

**VERIFIED** in `tests/test_api_observability.py` and the `container` CI job
(GitHub Actions Linux runner; Docker is not installed on the development
machine).

### 4.5 Privacy and retention

- `PRIVACY_NOTICE.md` is a plain-language notice marked *draft for ethics and legal review*; `docs/DATA_RETENTION.md` lists every place data can exist.
- `GET /privacy` serves the same facts (version, effective date, no-persistence claim, summary, explicit gaps) from `src/services/privacy.py`.
- A prediction writes no file: `tests/test_privacy.py` watches `builtins.open`, `io.open` and `os.open` during single, batch and abstaining predictions, and a companion test proves the watcher catches a write.
- The request model has no identifier field; an unexpected field such as `name` is a 422.
- Access logs carry no payload, so the log sink is not a second copy of the clinical data.

**VERIFIED** in `tests/test_privacy.py`; the container job also fetches
`/privacy` and asserts `"no_persistence":true`.

### 4.6 Access control and audit

- `CKD_API_TOKENS` maps opaque tokens (≥32 characters) to `viewer`, `clinician` or `admin`; roles are hierarchical and the service refuses to load a short token or unknown role.
- `require_role` is the single gate for clinician routes: it returns 503 when auth is unconfigured, 401 for a missing or wrong token (same response for both), and 403 when the role is insufficient.
- Every decision — allowed, denied, forbidden, unconfigured — writes one JSON line to `ethiockd.audit` with request ID, token label (`sha256(token)[:12]`), role, route template and outcome. No token, header or payload is logged.
- `GET /auth/whoami` proves a token and its role without exposing the token.
- The access log's exclusion of headers means the `Authorization` value never reaches it; a test asserts that.

**VERIFIED** in `tests/test_auth.py` and by `/auth/whoami` in the container job.

### 4.7 Clinician review packet

- `POST /review/packet` requires `clinician` or above; the auth dependency runs before body validation, so an unauthenticated caller gets 401, not a 422 echoing the body.
- The renderer is a pure function of the prediction result and the request row; `html.escape` applies to every dynamic value, including model-generated explanations and feature labels.
- Abstentions render as abstentions: no band, no score, no follow-up category, and the policy's reason is shown. A scored row shows the band, the score labelled "not a diagnosis; thresholds provisional", per-field provenance (provided/imputed), SHAP factors, a neutral follow-up category and limitations.
- Responses carry `Cache-Control: no-store`, `Pragma: no-cache`, `X-Robots-Tag: noindex` and a request-ID filename; there are no scripts, links or external assets.
- Follow-up categories are engineering wording derived from provisional bands; clinical sign-off is outstanding (ADR 0008).

**VERIFIED** in `tests/test_review_packet.py`.

### 4.8 Backend gaps

- No OIDC, session, token expiry or rotation; a token is a shared secret rather than a person, so two users of one token are indistinguishable (TD-02). Prediction routes remain unauthenticated until the deployment chooses clinician-only or kiosk-facing.
- No rate limiting.
- No TLS termination in the image; a reverse proxy must provide it.
- No consent record, retention job, deletion path or broader audit trail (TD-24). The notice, the no-persistence guarantee and auth-decision audit exist; clinical workflow audit does not.
- Band and follow-up wording in the review packet have no clinical sign-off; the packet prints its own provisional status.
- No batch exception-queue UI yet; `POST /predict/batch` returns JSON only.
- No persistence or audit store; restarting loses nothing because nothing is stored, but the auth audit is only as durable as the operator's log sink.
- `/metrics` is unauthenticated like the rest of the prototype.

---

## 5. ML training and inference

### 5.1 Training pipeline

```mermaid
flowchart LR
    RAW["UCI CKD CSV<br/>400 rows, 24 features"] --> LOAD["load_raw_tabular<br/>drop id, coerce numerics"]
    LOAD --> ENC["encode_tabular<br/>target clean + binary maps"]
    ENC --> SPLIT["stratified split<br/>80/20, seed 42"]
    SPLIT --> TRAIN["320 training rows"]
    SPLIT --> TEST["80 test rows"]
    TRAIN --> FIT["TabularPreprocessor.fit<br/>median / most_frequent / scaler"]
    FIT --> CAND["compare candidates<br/>5-fold CV accuracy"]
    CAND --> TUNE["GridSearchCV<br/>scoring=recall"]
    TUNE --> EVAL["evaluate on test<br/>accuracy, recall, specificity, F1, AUC, Brier,<br/>Wilson CIs, threshold sweep"]
    EVAL --> SAVE["save model + preprocessor +<br/>SHAP background + metrics + history"]
    TEST --> EVAL
```

**VERIFIED** in `scripts/train_baseline.py`, `src/data/preprocess.py`, `src/models/tabular_model.py`.

### 5.2 Candidate and tuning space

| Candidate | Grid |
|---|---|
| Logistic regression | `C ∈ {0.01, 0.1, 1, 10}` |
| Random forest | `n_estimators ∈ {100, 200}`, `max_depth ∈ {3, 5, None}` |
| XGBoost | `n_estimators ∈ {100, 200}`, `max_depth ∈ {3, 5}`, `learning_rate ∈ {0.05, 0.1}` |

Selection is by 5-fold cross-validated accuracy on the training split, then `GridSearchCV` with `scoring="recall"`. The saved winner is a random forest with 100 trees and `max_depth=3`.

**VERIFIED** from the saved model and `metrics_history.jsonl` (`best_params: {"max_depth": "3", "n_estimators": "100"}`).

### 5.3 Inference pipeline

```mermaid
flowchart LR
    IN["24 raw fields<br/>null allowed"] --> CANON["_canonical_frame<br/>require all keys"]
    CANON --> ENCODE["encoded_feature_frame<br/>binary map + numeric coercion"]
    ENCODE --> CHECK["invalid-value check<br/>non-null → NaN is an error"]
    CHECK --> IMP["numeric median<br/>binary mode"]
    IMP --> SCALE["StandardScaler"]
    SCALE --> PRED["model.predict<br/>threshold 0.5"]
    SCALE --> PROBA["model.predict_proba<br/>tree-vote fraction"]
    SCALE --> SHAP["TreeExplainer<br/>top 3 signed impacts"]
    PRED --> OUT["prediction / score / band /<br/>imputed fields / drivers / disclaimer"]
    PROBA --> OUT
    SHAP --> OUT
```

### 5.4 Evaluation reality

**VERIFIED:** the saved artifact reproduces `accuracy=0.975`, `recall=1.0`, `specificity=0.9333`, `AUC=0.9993`, `Brier=0.0214`, confusion `[[28,2],[0,50]]` on the 80-row test split.

**NOT VERIFIED:** generalization to any other population. The test set is 80 rows from the same 400-row UCI source. One patient changes accuracy by 1.25 percentage points.

### 5.5 Risk bands

`config.RISK_BAND_BOUNDS = (0.35, 0.65)`: `<= 0.35` LOW, `>= 0.65` HIGH, otherwise MODERATE. This is a judgement call, not a fitted or validated threshold. The binary verdict still uses `model.predict()` at 0.5.

**VERIFIED** in `config.py` and `tabular_model.risk_band`.

---

## 6. XAI workflow

```mermaid
flowchart TB
    MODEL["Saved model"] --> DISPATCH{"Explainer dispatch"}
    DISPATCH -->|"linear model"| LIN["LinearExplainer"]
    DISPATCH -->|"tree model"| TREE["TreeExplainer"]
    DISPATCH -->|"other"| KERN["KernelExplainer"]
    BG["shap_background.joblib<br/>training background sample"] --> LIN
    BG --> TREE
    BG --> KERN
    ROW["Transformed patient row"] --> LIN
    ROW --> TREE
    ROW --> KERN
    LIN --> IMPACTS["Signed SHAP impacts<br/>positive = raises CKD risk"]
    TREE --> IMPACTS
    KERN --> IMPACTS
    IMPACTS --> TOP["Top 3 features"]
    TOP --> SENT["explanation_to_sentence<br/>sign-aware prose"]
    TOP --> DRIVERS["shap_drivers[]<br/>feature, value, direction"]
```

**VERIFIED**
- Explainer selection is capability-based, not hardcoded to one model family.
- Sign fidelity is regression-tested: a feature that raises risk is never described as lowering it.
- The API returns the top three drivers with `direction ∈ {raises_risk, lowers_risk, neutral}`.
- SHAP is computed on the **transformed** row, so values are in scaled space; the API exposes the impact, not the raw clinical value.

**Limitations**
- No faithfulness or deletion/insertion test; SHAP is assumed to be a valid local attribution.
- No global explanation, dependence plot, or subgroup explanation.
- If a feature was imputed, its SHAP contribution is still shown and can dominate the top three.
- `KernelExplainer` is slow and would need latency controls if a non-tree model is selected.
- The explanation is associative, not causal.

---

## 7. Multimodal architecture (research only)

```mermaid
flowchart LR
    TAB["Tabular rows<br/>UCI 400"] --> TMLP["Tabular MLP"]
    IMG["Kidney CT images<br/>Cyst / Normal / Stone / Tumor"] --> RES["ResNet-18 encoder"]
    TXT["Synthetic clinical notes<br/>generated from labels"] --> TFIDF["TF-IDF"]
    TMLP --> CONCAT["Concatenate embeddings"]
    RES --> CONCAT
    TFIDF --> CONCAT
    CONCAT --> HEAD["Binary CKD head"]
    HEAD --> OUT["ckd / notckd"]
    PAIR["Synthetic label-consistent pairing<br/>seed 42 train / 43 test"] -.-> IMG
```

**PROVISIONAL**
- Imaging accuracy 83.9% comes from an earlier run; the current script defaults to 8 epochs, while the README says 3. The result cannot be reproduced without the Kaggle dataset.
- Fusion accuracy 88.75% underperforms the 97.5% tabular baseline.
- The pairing is synthetic: a tabular row is matched to an image of a compatible label, not to the same patient. The fusion result therefore measures plumbing and synthetic correlation, not clinical multimodal benefit.
- Text is generated from the label, so text performance is not evidence about real notes.

**VERIFIED:** the fusion and imaging modules are not imported by `ClinicalPredictionService` and cannot affect `/predict`.

---

## 8. Federated architecture (simulation and protocol prototype)

### 8.1 Flower simulation (single process)

```mermaid
flowchart TB
    DATA["Training split<br/>320 rows"] --> PART["partition_data<br/>3 disjoint shards"]
    PART --> C1["Client 1<br/>CKDClient"]
    PART --> C2["Client 2<br/>CKDClient"]
    PART --> C3["Client 3<br/>CKDClient"]
    C1 -->|"local SGD"| AGG["FedAvg<br/>10 rounds"]
    C2 -->|"local SGD"| AGG
    C3 -->|"local SGD"| AGG
    AGG -->|"global parameters"| C1
    AGG -->|"global parameters"| C2
    AGG -->|"global parameters"| C3
    AGG --> EVAL["Shared 80-row test set"]
    EVAL --> ACC["98.75% federated<br/>vs 100% centralized<br/>logistic regression"]
```

**SIMULATION**
- All clients run in one process via `flwr.simulation` on one machine. There is no network, no institution boundary, and no real data residency.
- `ray.init(num_cpus=2)` and a hardcoded Windows spill directory (`C:\Temp`) make the runner machine-specific.
- `Participation` correctly reports shortfalls when clients fail; this is a reporting strength.
- No differential privacy, secure aggregation, client drift, or non-IID stress test.

**VERIFIED:** the reported 98.75% vs 100% comparison is like-for-like logistic regression on the same split, per `scripts/train_federated.py`. It is **not** a clinical federated learning result.

### 8.2 Coordinator protocol (not deployed)

```mermaid
flowchart LR
    H1["Hospital A<br/>local logistic model"] -->|"HospitalUpdate<br/>params + counts"| C["Coordinator<br/>in memory"]
    H2["Hospital B"] -->|"HospitalUpdate"| C
    H3["Hospital C"] -->|"HospitalUpdate"| C
    C -->|"quorum >= 3<br/>row-weighted FedAvg"| G["GlobalModel<br/>coeffs + aggregate metrics"]
    G -->|"suppressed small cells"| R["Released aggregate"]
```

**PROTOTYPE.** `src/federated/contract.py` defines a versioned update that
cannot carry patient rows or unknown fields; `src/federated/coordinator.py`
enforces one schema per round, one update per hospital, a three-hospital quorum,
row-weighted averaging, and small-cell suppression. The HTTP adapter is
unauthenticated and in-memory; `/federated/health` reports both facts. There is
no differential privacy, secure aggregation, TLS, or durable store. Details and
limitations: `docs/FEDERATED_PROTOCOL.md`.

**VERIFIED:** the rules above are covered by `tests/test_federated_coordinator.py`
(contract rejection, quorum, duplicate, schema mismatch, weighted arithmetic,
suppression, HTTP round trip). The protocol has not been run between real
machines.

---

## 9. Patient screening data flows

### 9.1 CLI flow

```mermaid
sequenceDiagram
    autonumber
    actor P as Patient
    participant CLI as chatbot.py
    participant FSM as dialogue_fsm.py
    participant SVC as prediction path
    participant M as random forest

    P->>CLI: start consultation
    CLI->>FSM: build/advance DFA
    FSM-->>CLI: next question (24 fields)
    P->>CLI: answer or "unknown"
    CLI->>CLI: parse + validate
    CLI->>SVC: answers_to_feature_row
    SVC->>M: score
    M-->>SVC: class + probability
    SVC-->>CLI: label, score, band, imputed fields, top drivers
    CLI-->>P: result + caveats + disclaimer
    Note over CLI: no persistence; process exit discards the session
```

**VERIFIED:** `python -m src.agent.chatbot` is the only interactive UI; `--show-fsm` prints the automaton.

### 9.2 HTTP flow

```mermaid
sequenceDiagram
    autonumber
    actor C as Caller
    participant API as FastAPI
    participant S as ClinicalPredictionService
    participant A as saved artifacts

    C->>API: POST /predict (JSON)
    API->>API: Pydantic validation
    API->>S: predict_one
    S->>A: model / preprocessor / background (loaded once)
    S-->>API: response
    API-->>C: 200 + disclaimer
    Note over API: no auth, no persistence, no audit log, no rate limit
```

### 9.3 Batch flow

```mermaid
flowchart LR
    CSV["CSV or JSON rows"] --> READ["read_input<br/>DatasetSpec mapping"]
    READ --> SCORE["score_frame"]
    SCORE --> OUT["append prediction, p_ckd,<br/>risk_band, n_imputed,<br/>optional top_drivers"]
    OUT --> WARN["warn on rows with<br/>>50% imputed"]
```

**VERIFIED:** `scripts/predict.py` appends those columns and warns on heavy imputation. The API batch endpoint does not enforce a size limit.

### 9.4 What happens to data

- CLI: held in memory for the process; nothing written.
- API: held in memory for the request; no database, no log of payloads by default.
- Batch: reads a local file and writes a scored file; the caller controls retention.
- Legacy frontend: removed; it used `sessionStorage` for drafts and did not persist to a server.

**HISTORICAL** frontend detail is preserved in `docs/archive/frontend-v1/`.

---

## 10. Data and artifact inventory

| Asset | Status | Evidence |
|---|---|---|
| `data/raw/uci_ckd.csv` | committed, 400 rows, CC BY 4.0 | `git ls-files` |
| `data/raw/kidney_ct/` | present locally, 12,446 images, gitignored | directory count: Cyst 3709, Normal 5077, Stone 1377, Tumor 2283 |
| `data/raw/kidney_ct_flat/` | duplicate download, gitignored | disk inspection |
| `saved_models/tabular_model.joblib` | present, 120 KB, gitignored | file inspection |
| `saved_models/tabular_preprocessor.joblib` | present, gitignored | file inspection |
| `saved_models/tabular_calibrator.joblib` | present, sigmoid, gitignored | file inspection |
| `saved_models/shap_background.joblib` | present, gitignored | file inspection |
| `saved_models/imaging_model.pt` | present, 44.8 MB, gitignored | file inspection |
| `saved_models/fusion_model.pt` | present, gitignored | file inspection |
| `saved_models/tabular_metrics.json` | present, gitignored | reproduced exactly |
| `saved_models/manifest.json` | present, gitignored | verified by `scripts/verify_bundle.py` |
| `saved_models/metrics_history.jsonl` | present, gitignored | inspected |
| Ethiopian data | **absent** | registry placeholder only |
| Real clinical notes | **absent** | synthetic generation only |

A clean checkout can now build and prove the serving path with
`python scripts/bootstrap_artifacts.py`, which trains if needed, verifies the
manifest, and smoke-tests `ClinicalPredictionService`. `scripts/verify_bundle.py`
recomputes every recorded hash and exits non-zero on drift. The manifest is still
local and unsigned; it is not a substitute for a published, signed release.

---

## 11. Deployment topology today

```mermaid
flowchart LR
    DEV["Developer machine<br/>Windows + venv"] --> UV["uvicorn :8000"]
    DEV --> CLI["python -m src.agent.chatbot"]
    DEV --> PYTEST["pytest"]
    UV --> LOCAL["localhost only<br/>no TLS, no auth"]
    GHA["GitHub Actions<br/>tests.yml"] --> PYTEST
    GHA -.->|"no deploy job"| X["nothing"]
```

**VERIFIED:** there is no Dockerfile, no compose file, no cloud manifest, no deploy workflow, and no monitoring. CI runs tests only.

---

## 12. Architectural invariants worth keeping

1. **One inference path.** CLI, API, and batch share `ClinicalPredictionService`.
2. **One preprocessing definition.** `encoded_feature_frame` + saved `TabularPreprocessor`; no per-caller reimplementation.
3. **Fit on train only.** The preprocessor is fit after the split.
4. **Artifacts are self-describing.** The preprocessor carries feature names/order.
5. **Schema mismatch fails closed.** Service construction raises rather than scoring.
6. **Metrics are generated, not hand-copied.** `MODEL_CARD.md` is produced from `tabular_metrics.json`.
7. **Server paths never leave the server.** `/model` exposes hashes, not paths.
8. **Research modules are isolated.** They cannot silently change the live tabular prediction.

---

## 13. What is deliberately absent

- Frontend (removed 2026-11-28)
- Authentication / authorization
- Database / patient records / audit log
- Model registry / release process
- Monitoring / alerting / drift detection
- Docker / infrastructure-as-code
- Real Ethiopian data
- Real paired multimodal data
- Clinical validation or regulatory review

These absences are not oversights to hide; they define the distance between the current prototype and a deployable system.

---

## 14. Evidence commands

```powershell
venv\Scripts\python.exe -m pytest -q
venv\Scripts\python.exe -m uvicorn api.main:app --port 8000
# then GET /health, /model, POST /predict
git ls-files
git status --short
```

**Last verified:** 2026-12-09, `399 passed, 3 warnings`.
