# EthioCKD-Agent
# coming soon

[![tests](https://github.com/Bereket18/ckd-detection/actions/workflows/tests.yml/badge.svg)](https://github.com/Bereket18/ckd-detection/actions/workflows/tests.yml)

**Explainable federated multimodal learning for early detection of Chronic Kidney Disease**

An end-to-end research engineering system: a Python ML pipeline, a conversational CLI agent, and a
FastAPI inference backend — all honest about what is verified, what is provisional, and what is a
simulation. The legacy React frontend was removed on 2026-11-28; no web UI currently ships. See
[FRONTEND_REMOVAL_REPORT.md](FRONTEND_REMOVAL_REPORT.md) and
[PROPOSED_ARCHITECTURE.md](PROPOSED_ARCHITECTURE.md).

---

## What EthioCKD is

Chronic kidney disease is often diagnosed late, when treatment options are limited. In Ethiopia, limited specialist capacity and screening infrastructure make early detection difficult — the setting this project is designed to study, not a setting in which it has been validated.

This project builds a complete CKD risk-screening system with three goals:

1. **Accuracy with honesty** — every reported metric is measured on a clean held-out test set, with confidence intervals, and labelled ✅ VERIFIED / ⚠️ PROVISIONAL / SIMULATION as appropriate.
2. **Explainability** — every prediction is accompanied by the three features that most influenced it and the direction of each, so a patient or clinician understands *why*.
3. **Extensibility** — the system is designed to ingest new datasets (Ethiopian hospital data, when available) without rewriting the model.

---

## Results at a glance

All figures are from an 80-row held-out test set with Wilson 95% confidence intervals. On 80 rows, one misclassified patient moves accuracy by 1.25 points — the intervals are not decoration.

| Component | Result | Status |
|---|---|---|
| Tabular baseline (random forest) | **97.50%** accuracy `[91.3, 99.3]` · **100% recall** `[92.9, 100]` · 93.33% specificity `[78.7, 98.2]` — 0 false negatives in 50 CKD cases | ✅ VERIFIED |
| Federated learning (3 simulated hospitals, FedAvg) | **98.75%** `[93.3, 99.8]` federated vs **100%** `[95.4, 100]` centralized (same logistic regression, same split) — federating cost one patient in 80, within noise at this sample size | ✅ VERIFIED |
| Conversational agent | End-to-end working; two real bugs found and fixed via live testing before demo | ✅ VERIFIED |
| Imaging classifier (ResNet-18) | 83.9% test accuracy reported from an earlier run after a documented class-imbalance fix | ⚠️ PROVISIONAL — earlier pipeline; the current script defaults to 8 epochs and has not been re-run |
| Multimodal fusion | **88.75%** — a **negative result vs baseline, correctly diagnosed**: synthetic tabular-imaging pairing carries no real per-patient signal | ⚠️ PROVISIONAL — same caveat |

> **Leakage bug fixed.** The earlier reported baseline (98.75% / 98%) was inflated because the imputer and scaler were fit on all 400 rows before splitting. Full details and every fix are in [AUDIT.md](AUDIT.md).

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                     Interfaces                           │
│                                                          │
│  CLI Agent (Python)          HTTP API (FastAPI)          │
│  src/agent/chatbot.py        api/                        │
│  Conversational Q&A,         /health  /model             │
│  SHAP explanations           /predict /predict/batch     │
└────────────────┬────────────────────┬───────────────────┘
                 │                    │
                 └──────────┬─────────┘
                            │
              ┌─────────────▼────────────────┐
              │  ClinicalPredictionService   │
              │  src/services/               │
              │  Loads artifacts, scores,    │
              │  explains via SHAP           │
              └─────────────┬────────────────┘
                            │
              ┌─────────────▼──────────────────────────────────────┐
              │                  ML Pipeline                       │
              │                                                    │
              │  src/data/          src/models/      src/explain/ │
              │  preprocess.py      tabular_model    shap_utils.py│
              │  datasets.py        imaging_model    (SHAP v0.51) │
              │  load_tabular.py    text_model                    │
              │  pair_modalities.py fusion_model                  │
              │                                                    │
              │  src/federated/     src/agent/                    │
              │  Flower FedAvg      dialogue_fsm.py               │
              │  simulation         DFA-driven Q&A                │
              └────────────────────────────────────────────────────┘
```

The FastAPI backend and the CLI agent are on `main`. The legacy React frontend was removed on
2026-11-28; its specifications are archived at
[docs/archive/frontend-v1/](docs/archive/frontend-v1/README.md).

---

## Key capabilities

### Tabular ML pipeline

Classical ML baseline (logistic regression / random forest / XGBoost candidates) over the 24-feature UCI CKD dataset. Train/test split and preprocessing are strictly leak-free — the `TabularPreprocessor` is fit on training data only and the learned transforms are saved alongside the model so training and inference cannot drift.

```bash
python scripts/bootstrap_artifacts.py  # train, verify the bundle, smoke-test serving
python scripts/train_baseline.py       # training entry point (bootstrap calls this)
python scripts/train_baseline.py --list-datasets
python scripts/train_baseline.py --dataset uci,ethiopian --out-suffix combined
```

### SHAP explainability

Every prediction includes the top-3 features and the **direction** of each (raising or lowering risk). The explainer is selected by model capability (`LinearExplainer` / `TreeExplainer` / `KernelExplainer`) — a bug in the original code used `LinearExplainer` for all three candidates, producing `InvalidModelError` when the random forest won cross-validation. Fixed.

### Conversational agent (DFA-driven)

The questionnaire is a formally specified deterministic finite automaton — not a while loop that happens to work. Four machine properties are checked at runtime and tested independently: totality (δ defined for every state × input), determinism, reachability, and termination.

```bash
python -m src.agent.chatbot           # run a consultation
python -m src.agent.chatbot --show-fsm  # print the DFA: Q, Σ, δ table, accepted language
```

Patients can answer `unknown` for any field — it is imputed by the trained preprocessor, and the result names which fields were estimated.

### Federated learning (SIMULATION + protocol prototype)

Three simulated hospital clients using [Flower](https://flower.ai/) FedAvg. The simulation runs locally — there is no real multi-hospital deployment. This is stated explicitly, not implied otherwise.

```bash
python scripts/train_federated.py   # runs 10 rounds; prints per-round accuracy + like-for-like central comparison
```

Separately, `src/federated/contract.py` and `src/federated/coordinator.py` define a versioned hospital → coordinator protocol: model parameters plus aggregate counts, a three-hospital quorum, row-weighted averaging, one schema per round, and suppressed small cells. It is **unauthenticated, in-memory and has no differential privacy or secure aggregation** — a protocol prototype, not a deployment. See [docs/FEDERATED_PROTOCOL.md](docs/FEDERATED_PROTOCOL.md).

### Multimodal pipeline (SIMULATION)

Tabular + imaging (ResNet-18 on Kaggle CT data) + text (synthetic clinical notes, TF-IDF). The tabular-imaging pairing is synthetic (label-consistent, not real per-patient correspondence). The fusion result (88.75%) underperforms the tabular baseline, and the reason is diagnosed and documented — not buried.

### Dataset ingestion layer

New CKD datasets can be registered without rewriting the model. Map column names and value translations into a `DatasetSpec`, and the pipeline handles combination, reduced-feature training, and schema integrity checks.

```bash
# data/README.md — full walkthrough
python scripts/train_baseline.py --list-datasets
```

### Batch scoring and external validation

```bash
python scripts/predict.py --input patients.csv --output scored.csv
python scripts/predict.py --input patients.csv --explain    # add top-3 SHAP per row
python scripts/predict.py --input clinic.csv --dataset clinic
```

Adds `status`, `prediction`, `p_ckd`, `risk_band`, and `n_imputed` to every row. The shared evidence policy abstains on empty/core-incomplete rows and caps HIGH at MODERATE for rows with at least half their features imputed; the summary reports both outcomes explicitly.

### FastAPI inference backend

Ten endpoints, covered by `tests/test_api_contract.py`,
`tests/test_api_observability.py`, `tests/test_privacy.py`,
`tests/test_auth.py` and `tests/test_review_packet.py`:

| Endpoint | Description |
|---|---|
| `GET /health` | Verbose component status: model, preprocessor, SHAP, schema compatibility |
| `GET /health/live` | Process liveness only |
| `GET /health/ready` | Real readiness: one inference and SHAP call, 503 on failure |
| `GET /model` | Model metadata, version, feature schema, performance metrics |
| `POST /predict` | Single patient assessment with optional SHAP explanation |
| `POST /predict/batch` | CSV or JSON batch scoring, bounded by bytes and rows |
| `GET /metrics` | Prometheus request, error, abstention, latency and model series |
| `GET /privacy` | Notice version, effective date, no-persistence claim and stated gaps |
| `GET /auth/whoami` | Authenticated role and token label (503 when auth is not configured) |
| `POST /review/packet` | Clinician-gated one-page review packet as HTML (`no-store`, abstentions stay abstentions) |

Every prediction response carries `status` (`ok`, `low_evidence`, `insufficient_data`) and an `evidence` summary. When the policy abstains, `prediction`, `ckd_score` and `risk_band` are `null`: the API never returns a band from an empty or core-incomplete row. See [docs/adr/0001-evidence-policy.md](docs/adr/0001-evidence-policy.md).

### Privacy and retention

The service does not persist a clinical payload. A request is scored in memory and
returned; nothing is written to disk, a database or a queue. Access logs carry a
request ID, method, route template, status and duration — never the body, query
string or headers. `GET /privacy` serves the notice facts, and
[PRIVACY_NOTICE.md](PRIVACY_NOTICE.md) plus
[docs/DATA_RETENTION.md](docs/DATA_RETENTION.md) state what exists and what does
not. A prediction writing no file is enforced by tests, not just documented. The
notice is **draft for ethics and legal review**; consent, authentication, audit
and deletion remain open (TD-02, TD-24), so real patient data must not be entered
yet.

### Access control (foundation)

Clinician-only routes are gated by `require_role`, a bearer-token dependency with
three hierarchical roles (`viewer` < `clinician` < `admin`). Tokens are supplied
by the deployment in `CKD_API_TOKENS` as a JSON object of token to role; a token
shorter than 32 characters or an unknown role refuses to load. With no tokens
configured, gated routes return **503** rather than running anonymously.

Every decision writes one audit line (event, UTC time, request ID, token label,
role, route template, outcome) to the `ethiockd.audit` logger. Neither the token
nor the request body is logged; a token is identified by `sha256(token)[:12]`.

This is not a complete identity system: there is no OIDC, no session, no token
expiry or rotation, and two users of one token are indistinguishable. Prediction
routes remain unauthenticated until a deployment decides whether they are
clinician-only or kiosk-facing. See
[docs/adr/0007-auth-roles-audit.md](docs/adr/0007-auth-roles-audit.md) and TD-02.

### Clinician review packet

`POST /review/packet` (requires `clinician` or above) returns a single-page,
print-ready HTML packet from one assessment: result band, the model score marked
as unvalidated, an evidence table showing which fields were provided versus
imputed, the main SHAP factors, a neutral follow-up category, limitations, and a
reviewer line for the printed paper record.

An abstention stays an abstention: the packet shows the reason and no band,
score or category. Responses are `Cache-Control: no-store`, `noindex`, contain
no scripts or external assets, and every dynamic value is escaped. The packet is
generated in memory and not stored. Band and follow-up wording are provisional
pending clinical sign-off; the packet says so. See
[docs/adr/0008-clinician-review-packet.md](docs/adr/0008-clinician-review-packet.md).

### Frontend status

**No web frontend currently ships.** The legacy React application was removed on 2026-11-28 after
its own gates passed (513 Vitest tests, TypeScript strict, ESLint zero-warning). The removal was a
scope decision, not a quality verdict. Its reusable patterns — schema-driven intake, accessible
navigation, path redaction, bilingual patient copy — are preserved in the archived specification and
carried forward as recommendations, not as current capability.

The current user-facing interfaces are the CLI agent and the FastAPI `/docs` page. A replacement is
proposed in [PROPOSED_ARCHITECTURE.md](PROPOSED_ARCHITECTURE.md) and
[FEATURE_RECOMMENDATIONS.md](FEATURE_RECOMMENDATIONS.md).

---

## Verified results detail

### Tabular baseline

Measured on an 80-row held-out test set after the train/test leakage bug was fixed.

| Metric | Value | 95% CI (Wilson) |
|---|---|---|
| Accuracy | 97.50% | [91.3, 99.3] |
| Recall (sensitivity) | 100% | [92.9, 100] |
| Specificity | 93.33% | [78.7, 98.2] |
| False negatives | 0 / 50 CKD cases | — |
| False positives | 2 / 30 non-CKD cases | — |

Winning model: random forest (cross-validation on training set). The leakage fix changed the winner from logistic regression — the two are coupled findings; see [AUDIT.md](AUDIT.md) P0-3 and P0-5.

### Federated learning

| Configuration | Accuracy | 95% CI |
|---|---|---|
| Federated (FedAvg, 3 clients, 10 rounds) | 98.75% | [93.3, 99.8] |
| Centralized (same logistic regression, same split) | 100% | [95.4, 100] |
| Cost of federating | 1 patient / 80 | within noise |

The earlier claim that federation cost *no* accuracy compared federated logistic regression against the *random forest* baseline — a different model family. AUDIT.md P1-9.

---

## Provisional results (require Kaggle CT dataset to re-run)

| Component | Result | Caveat |
|---|---|---|
| Imaging (ResNet-18) | 83.9% test accuracy | Reported from an earlier run; the current script defaults to 8 epochs and has not been re-run |
| Multimodal fusion | 88.75% | Measured pre-fix; synthetic pairing means this will move when the tabular pipeline is re-run |

Both require the ~12,446-image Kaggle "CT Kidney Dataset" which is not committed to this repository.

---

## Data sources

| Dataset | Role | License | Status |
|---|---|---|---|
| UCI CKD (400 records) | Primary training/test data | CC BY 4.0 | Committed to `data/raw/uci_ckd.csv` |
| Kaggle CT Kidney Dataset (~12,446 images) | Imaging modality substitute | CC BY-SA 4.0 | Not committed; download separately |
| St. Paul's Hospital MMC CKD study (1,718 records) | Ethiopian validation target | Pending | Request sent; not yet received |

Real patient data is permanently blocked by `.gitignore`. The ingestion code is in place and tested — adding a new dataset is a `DatasetSpec` entry and one command, not a refactor.

---

## Quick start

```bash
git clone https://github.com/Bereket18/ckd-detection.git
cd ckd-detection

# Core setup (data + classical ML + agent)
make setup                          # creates venv, installs requirements.txt
python scripts/bootstrap_artifacts.py  # trains, verifies hashes, smoke-tests serving
python -m src.agent.chatbot         # run a consultation

# Heavier dependencies (imaging, federated learning, SHAP)
make setup-advanced

# Container (optional; Docker required)
SOURCE_COMMIT=$(git rev-parse HEAD) docker compose up --build

# Test suite (399 tests)
make test
```

Three other entry points:

```bash
python -m src.agent.chatbot --show-fsm          # inspect the DFA
python scripts/predict.py --input patients.csv --output scored.csv
python scripts/make_model_card.py               # regenerate MODEL_CARD.md from metrics
python scripts/predict.py --input export.csv --dataset ethiopian   # apply that spec's column mapping
python scripts/predict.py --input patients.csv --explain           # top-3 SHAP drivers per row
```

`--input` names the file to read; `--dataset` names a **registered
`DatasetSpec`** whose `column_map` / `value_map` is applied to it, so a foreign
export is mapped by the spec that already describes that source rather than by
renaming headers by hand. `python scripts/train_baseline.py --list-datasets`
prints what is registered (`uci` and the `ethiopian` placeholder).

It appends `status`, `prediction`, `p_ckd`, `score_kind`, `risk_band`, and
**`n_imputed`** to every input row. `score_kind` says whether `p_ckd` is a
calibrated probability (`calibrated`) or the model's raw score from a bundle
with no calibrator (`uncalibrated`). `n_imputed` is not bookkeeping: a nearly
empty row otherwise gets a confident-looking score with nothing to signal how
little of it came from the patient. Rows with at least half their features
imputed are marked `low_evidence` and their HIGH band is capped at MODERATE.
Rows missing a core field receive no prediction and no band. An entirely
**absent** column is refused rather than imputed, for the same reason
`--features all` is refused across mismatched schemas.

### Reproducible artifacts

`saved_models/` is gitignored, so every checkout regenerates the bundle. Training
now writes `saved_models/manifest.json` beside it, recording the git commit, the
training command, the source-data hashes, the feature schema, and the SHA-256 of
every artifact including the calibrator. `scripts/verify_bundle.py` recomputes
those hashes and reloads the preprocessor and model to check the schema. See
[docs/ARTIFACT_PROMOTION.md](docs/ARTIFACT_PROMOTION.md) before quoting a bundle
outside the local machine.

### Containerised serving

```bash
SOURCE_COMMIT=$(git rev-parse HEAD) docker compose up --build
curl -fsS http://127.0.0.1:8000/health/ready
```

The image is CPU-only, non-root and read-only at runtime; it builds and verifies
the bundle during the build. `/health/live` is process liveness, `/health/ready`
runs a real inference and SHAP call, every response carries `X-Request-ID`, and
`/metrics` exposes request, error, abstention and latency series. Access logs
contain the route template and no payload. There is **no TLS and no
authentication** — keep it on loopback. See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

### FastAPI backend

```bash
pip install -r requirements.txt
uvicorn api.main:app --port 8000
# → http://localhost:8000/docs
```

### Frontend

There is no frontend to start. Use the API documentation at `http://localhost:8000/docs`, the CLI
agent, or `scripts/predict.py` for batch scoring. Any replacement frontend is future work; see
[DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md).

---

## Project structure

```
config.py                    # single source of truth: paths, feature list, prompts, seeds
src/
  data/
    datasets.py              # dataset registry: maps any CKD CSV onto the canonical features
    load_tabular.py          # UCI CKD dataset loader
    preprocess.py            # encoding, imputation, scaling, splitting (leak-free)
    load_imaging.py          # Kaggle CT dataset fetch + train/val/test split
    pair_modalities.py       # synthetic tabular-imaging pairing (SIMULATION — documented)
  models/
    tabular_model.py         # baseline: candidate comparison, tuning, evaluation, Wilson CIs,
                             #   risk bands, Brier score, threshold sweep
    calibration.py           # out-of-fold calibrator, one-SE selection, ECE/reliability
    artifact_manifest.py     # bundle identity: hashes, schema, data, git commit, verify
    imaging_model.py         # ResNet-18 transfer learning
    text_model.py            # synthetic clinical notes + TF-IDF
    fusion_model.py          # multimodal fusion (tabular MLP + imaging encoder + text encoder)
  federated/
    client.py                # Flower client wrapping the tabular model
    server.py                # FedAvg simulation runner
    contract.py              # versioned hospital-update / aggregate models
    coordinator.py           # quorum coordinator + HTTP adapter (in memory)
  explain/
    shap_utils.py            # explainer dispatch, sign-correct sentence generation
  agent/
    dialogue_fsm.py          # the questionnaire as an explicit DFA — the spec the loop executes
    chatbot.py               # conversational interface — the CLI user-facing layer
  services/
    clinical_prediction.py   # framework-independent inference service (used by the API)
    metrics.py               # dependency-free Prometheus registry
    privacy.py               # notice facts served at /privacy
api/                         # FastAPI application
  main.py                    # app, CORS policy, observability middleware
  observability.py           # request IDs + JSON access logs
  schemas.py                 # Pydantic models for all 24 fields + response types
  routes/
    health.py · model.py · assessment.py · metrics.py · privacy.py
Dockerfile                   # CPU-only image; builds and verifies the bundle
compose.yaml                 # loopback, read-only, health-checked local run
docs/archive/frontend-v1/    # HISTORICAL: removed frontend specifications
scripts/
  train_baseline.py          # trains, evaluates, gates on recall, saves metrics + manifest
  bootstrap_artifacts.py     # clean-checkout train + verify + serving smoke test
  verify_bundle.py           # recompute manifest hashes; non-zero exit on mismatch
  predict.py                 # batch scoring: score a CSV, and evaluate it if it has labels
  make_model_card.py         # regenerates MODEL_CARD.md from the metrics file (--check in CI)
  ...                        # one entry point per remaining training/data task
notebooks/                   # executed EDA (missingness, class balance, distributions)
tests/                       # pytest — 399 tests across every module
MODEL_CARD.md                # generated: intended use, measured performance, limitations
saved_models/                # trained models, metrics, manifest (regenerable, not committed)
data/
  raw/uci_ckd.csv            # UCI CKD dataset (committed, CC BY 4.0)
  README.md                  # data sourcing, licensing, how to add a dataset
AUDIT.md                     # engineering audit + full record of every fix applied
```

---

## Model limitations

- **80 test rows.** Every confidence interval is 4–20 points wide. Differences of one or two patients between components are not distinguishable at this sample size.
- **`p_ckd` is calibrated on UCI data, and that calibration does not travel.** The saved bundle carries a post-hoc calibrator (currently Platt/sigmoid, fitted on out-of-fold training predictions), so on this population the score can be read as a probability. It has not been calibrated or validated on Ethiopian patients, and a score of 0.80 must not be read as "80% of local patients" without that external work. Responses carry `score_kind` so a bundle without a calibrator is labelled rather than implying otherwise; the model card reports the measured Brier/ECE comparison and reliability table.
- **Missing data is dangerous — and now gated on every inference path.** The preprocessor imputes missing fields from the training population, so a score built from mostly imputed inputs is not evidence. `EvidencePolicy` runs before inference in the API, `scripts/predict.py`, and the interactive agent: an empty or core-incomplete row returns `insufficient_data` with no prediction and no band, and a half-imputed row cannot present a `HIGH` band. The policy is **provisional pending clinical review**; see [docs/adr/0001-evidence-policy.md](docs/adr/0001-evidence-policy.md).
- **Fusion underperforms the tabular baseline** because the tabular-imaging pairing is synthetic. This is documented, not hidden.
- **The multi-dataset ingestion path is tested but not yet exercised on real foreign data.** The registered `ethiopian` spec is a placeholder whose column mapping has never been checked against the actual file — because the file has not arrived.
- **Federated learning is a local simulation.** Three clients on one machine. No real network, no real institution separation.

---

## Clinical safety disclaimer

This system is a **research prototype**, not a clinically validated diagnostic tool. It has not been evaluated in a clinical setting, has not been reviewed by medical professionals for this use case, and must not be used to make or influence clinical decisions. Any clinical application would require prospective validation, regulatory approval, and integration with clinical workflows by qualified professionals.

---

## Research integrity

Every number in this repository is from an actual executed run. Results are labelled with their verification status. The train/test leakage bug that inflated earlier results is documented in full in [AUDIT.md](AUDIT.md) alongside every other finding. Negative results (fusion underperformance) are reported and diagnosed, not buried. The federated accuracy comparison was corrected when it was found to be model-for-model inconsistent.

[AUDIT.md](AUDIT.md) is the authoritative record of what was wrong and what was fixed.
[MODEL_CARD.md](MODEL_CARD.md) is the single place to look before quoting any figure.

---

## Documentation index

| Document | Purpose |
|---|---|
| [README.md](README.md) | This file — project overview |
| [AUDIT.md](AUDIT.md) | Engineering audit: 23 findings, all closed, with evidence |
| [MODEL_CARD.md](MODEL_CARD.md) | Model card: intended use, metrics, limitations, measured calibration |
| [PROJECT_AUDIT.md](PROJECT_AUDIT.md) | Full audit, scorecard, findings, risks |
| [CURRENT_ARCHITECTURE.md](CURRENT_ARCHITECTURE.md) | What the repository actually contains now |
| [PROPOSED_ARCHITECTURE.md](PROPOSED_ARCHITECTURE.md) | Proposed replacement architecture |
| [FEATURE_RECOMMENDATIONS.md](FEATURE_RECOMMENDATIONS.md) | Prioritised feature set |
| [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md) | Debt register with evidence and fixes |
| [DEVELOPMENT_ROADMAP.md](DEVELOPMENT_ROADMAP.md) | Phased delivery plan |
| [RESEARCH_AND_METHODOLOGY_REVIEW.md](RESEARCH_AND_METHODOLOGY_REVIEW.md) | Methods, validity, novelty review |
| [FRONTEND_REMOVAL_REPORT.md](FRONTEND_REMOVAL_REPORT.md) | Frontend removal scope and evidence |
| [docs/adr/0001-evidence-policy.md](docs/adr/0001-evidence-policy.md) | ADR: minimum-evidence policy, core panel, abstention |
| [docs/adr/0002-probability-calibration.md](docs/adr/0002-probability-calibration.md) | ADR: post-hoc calibration, one-SE method selection, `score_kind` |
| [docs/adr/0003-artifact-manifest.md](docs/adr/0003-artifact-manifest.md) | ADR: bundle manifest, verification rules, clean-checkout bootstrap |
| [docs/adr/0004-federated-contract.md](docs/adr/0004-federated-contract.md) | ADR: federated update contract, quorum coordinator, suppression |
| [docs/adr/0005-deployment-baseline.md](docs/adr/0005-deployment-baseline.md) | ADR: container, readiness, request IDs/logs, metrics, limits |
| [docs/adr/0006-privacy-no-persistence.md](docs/adr/0006-privacy-no-persistence.md) | ADR: no-persistence baseline, served notice, write-watcher tests |
| [docs/adr/0007-auth-roles-audit.md](docs/adr/0007-auth-roles-audit.md) | ADR: bearer-token roles, 503 when unconfigured, payload-free audit |
| [docs/adr/0008-clinician-review-packet.md](docs/adr/0008-clinician-review-packet.md) | ADR: HTML review packet, honest abstention, no-store, provisional wording |
| [PRIVACY_NOTICE.md](PRIVACY_NOTICE.md) | Plain-language notice (draft for ethics and legal review) |
| [docs/DATA_RETENTION.md](docs/DATA_RETENTION.md) | Every place data can exist, and who owns it |
| [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) | Build/run/rollback runbook and configuration |
| [docs/FEDERATED_PROTOCOL.md](docs/FEDERATED_PROTOCOL.md) | Protocol shape, release rules, and what it does not protect |
| [docs/ARTIFACT_PROMOTION.md](docs/ARTIFACT_PROMOTION.md) | Checklist for promoting and verifying a bundle |
| [docs/archive/frontend-v1/](docs/archive/frontend-v1/README.md) | HISTORICAL: removed frontend specifications |
| [data/README.md](data/README.md) | Data sourcing, licensing, ingestion walkthrough |
| [REPOSITORY_GOVERNANCE.md](REPOSITORY_GOVERNANCE.md) | Development conventions |
| [GITHUB_REPOSITORY_AUDIT.md](GITHUB_REPOSITORY_AUDIT.md) | Repository professionalization audit |

---

## Development workflow

```
git checkout main && git pull
git checkout -b feat/my-feature
# implement + test
git add <specific files>
git commit -m "feat(scope): description"
git push -u origin feat/my-feature
# open PR → CI passes → merge → delete branch
```

### Platforms

- **GitHub:** <https://github.com/Bereket18/ckd-detection> — source of truth.
- **GitLab:** <https://gitlab.com/bereketadamsseged/ckd-detection> — public mirror with the same branches and tags.

Every push to GitHub is mirrored to GitLab by `.github/workflows/mirror-gitlab.yml`; GitLab CI is configured to run the same suite and bootstrap through `.gitlab-ci.yml`. As of 2026-12-08 GitLab pipelines are blocked by the account's CI minutes quota (`ci_quota_exceeded`), so only GitHub Actions is currently validating pushes; see TD-26. Do not push directly to GitLab - the next mirror run will overwrite it.

See [REPOSITORY_GOVERNANCE.md](REPOSITORY_GOVERNANCE.md) for the full conventions: branch naming, Conventional Commits, PR checklist, CI architecture, secrets policy, and research integrity rules.

---

## License

MIT — see [License.txt](License.txt).
