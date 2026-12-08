# Federated update protocol (prototype)

**Status:** contract and in-memory coordinator implemented; not deployed.
**Scope:** a hospital node and a central coordinator exchanging model updates and
aggregate reports. No patient rows leave a hospital.

This document describes what the code actually enforces. Where a property is
missing it says so, because a federation that looks private but is not is worse
than an honest simulation.

---

## 1. Roles

| Role | Code | Does |
|---|---|---|
| Hospital node | not yet a standalone service | Trains a local logistic regression, computes aggregate metrics, sends one update per round. |
| Coordinator | `src/federated/coordinator.py` | Validates updates, holds one round in memory, releases a weighted global model after quorum. |
| Contract | `src/federated/contract.py` | Pydantic models that reject anything outside the allowed shape. |

The existing Flower simulation (`src/federated/client.py`, `server.py`) is a
separate, single-process study of FedAvg. This protocol is the network-shaped
path and does **not** replace it.

## 2. Why logistic regression

FedAvg averages a parameter vector. Logistic regression has one
(`coefficients` + `intercept`) whose order is defined by the feature schema.
A random forest does not have a comparable vector, and averaging trees is not
the same model. The clinical agent still serves the tabular random forest; the
federated path is a research path and must be labelled as such.

## 3. Update shape

One `HospitalUpdate`, one hospital, one round:

| Field | Rule |
|---|---|
| `contract_version` | `"1.0"` |
| `round_id` | `[a-z0-9][a-z0-9._-]{0,63}` |
| `hospital_id` | `h-` + 16 hex chars, from `pseudonymize(site_name, salt)` |
| `model_kind` | `"logistic_regression"` |
| `feature_schema_sha256` | 64 lowercase hex; hash of the ordered feature list |
| `n_features` | 1–512, must equal `len(coefficients)` |
| `coefficients` | finite floats, length `n_features` |
| `intercept` | finite float |
| `n_train_rows` | 20–10,000,000 |
| `n_positive`, `n_negative` | must sum to `n_train_rows` |
| `local_metrics` | optional aggregate only — `n_evaluated` plus accuracy, sensitivity, specificity, Brier |
| `submitted_at` | timezone-aware timestamp |

All models set `extra="forbid"`. A client cannot add `patient_rows`, `notes`,
or any other field; the request is rejected with 422. `local_metrics` cannot
report a rate with `n_evaluated == 0`, and `n_evaluated` cannot exceed
`n_train_rows`.

The feature schema hash is the same stable JSON hash used by the artifact
manifest (`sha256_json` over the ordered feature list), so a hospital and the
coordinator can compare schema identity without exchanging the schema itself.

## 4. Coordinator rules

- **Quorum before release.** At least `MIN_HOSPITALS` (3) hospitals must submit
  before `aggregate` returns anything. Three is a provisional engineering floor,
  not a statistical recommendation.
- **One schema per round.** The first accepted update fixes `model_kind`,
  `feature_schema_sha256` and `n_features`; later updates must match.
- **One update per hospital per round.** A duplicate pseudonym is rejected.
- **No updates after aggregation.** A round is closed once a model is released;
  the next round needs a new `round_id`.
- **Row-weighted average.** Coefficients, intercept, class counts and metrics are
  weighted by local row counts (metrics by `n_evaluated`). An unweighted mean
  over hospitals of different sizes would be a different, wrong number.
- **Aggregation is idempotent.** Repeating `aggregate` returns the stored model
  rather than recomputing a new one.
- **Status leaks no roster.** `GET /federated/rounds/{id}` returns counts, not
  hospital IDs.

### Small-cell suppression

Released aggregates withhold class counts when either the total positive or
total negative count is below `MIN_REPORT_CELL` (10). Metrics are withheld when
fewer than three sites report them or fewer than 10 rows were evaluated. A
withheld field is `null` **and** listed in `suppressed` — it is never silently
omitted or replaced with zero.

Ten is a provisional engineering default. It is not a privacy proof: rates and
model parameters can still reveal information. See §6.

## 5. HTTP surface

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/federated/health` | Contract version, quorum, and explicit `authenticated: false`, `persistent: false` |
| `POST` | `/federated/rounds` | Create a round: `{"round_id": "..."}` |
| `GET` | `/federated/rounds/{id}` | Public status (counts, schema, state) |
| `POST` | `/federated/rounds/{id}/updates` | Submit one hospital update |
| `POST` | `/federated/rounds/{id}/aggregate` | Release the global model if quorum is met |
| `GET` | `/federated/rounds/{id}/model` | Fetch the released model (409 before aggregation) |

Run it on loopback:

```bash
uvicorn src.federated.coordinator:app --host 127.0.0.1 --port 8081
```

```bash
curl -s -X POST http://127.0.0.1:8081/federated/rounds \
  -H 'content-type: application/json' \
  -d '{"round_id":"pilot-1"}'

curl -s -X POST http://127.0.0.1:8081/federated/rounds/pilot-1/updates \
  -H 'content-type: application/json' \
  -d @hospital-update.json

curl -s -X POST http://127.0.0.1:8081/federated/rounds/pilot-1/aggregate
```

The body's `round_id` must match the URL or the request is a 422.

## 6. What this does **not** protect against

These are not future polish items; they are reasons this cannot touch real
patient data today.

- **No authentication or authorisation.** Anyone who can reach the port can
  create a round, submit an update, or aggregate. Hospital IDs are pseudonyms,
  not credentials.
- **No transport security.** Run over TLS inside a trusted boundary; the
  prototype does not terminate TLS itself.
- **No differential privacy.** Coefficients are exact local model parameters.
  Membership inference and model inversion are plausible against exact updates,
  especially with few sites. No noise, clipping, or privacy budget is applied.
- **No secure aggregation.** The coordinator sees each hospital's update in
  clear before averaging. A compromised coordinator sees everything each site
  sent.
- **No durable storage or audit trail.** Rounds live in process memory. A
  restart loses an open round; there is no record of who submitted what.
- **Suppression is not anonymisation.** Small-cell suppression reduces, but does
  not eliminate, disclosure from aggregate counts and rates.
- **No clinical validation.** Quorum and cell floors are engineering defaults.
  The model parameters themselves come from a logistic regression study on UCI
  data, not from Ethiopian patients.

## 7. What a real deployment would need

1. Hospital enrollment with mTLS and signed updates; a coordinator that
   authenticates each site and records an audit log.
2. Secure aggregation and/or a DP mechanism with a stated budget, plus a
   threat model reviewed by someone other than the implementer.
3. A durable, access-controlled round store.
4. A governance process for schema changes, round scheduling, and withdrawal.
5. Clinical and ethics review of the federated model, not only the centralized
   one.
6. External validation before any result is described as clinically useful.

Until those exist, describe this as a **protocol prototype**.
