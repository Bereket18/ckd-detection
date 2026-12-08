# ADR 0004 — Federated update contract and quorum coordinator

- **Status:** Accepted (prototype)
- **Date:** 2026-12-08
- **Deciders:** Engineering
- **Related:** `docs/FEDERATED_PROTOCOL.md`, `TECHNICAL_DEBT.md` TD-15

## Context

The repository has two federated surfaces:

1. A Flower simulation of FedAvg over three shards on one machine. It proves the
   averaging arithmetic and honestly reports participation shortfalls, but it
   has no network boundary, no contract, and no coordinator.
2. No multi-institution protocol at all: nothing defined what a hospital may
   send, what the coordinator may release, or when a release is too small to be
   safe.

The project's stated architecture is "patient data stays local; a central
coordinator aggregates model updates and filtered aggregate reports only."
That sentence needed an enforceable shape before any hospital integration work.

## Decision

Implement a versioned contract (`src/federated/contract.py`) and an in-memory
coordinator (`src/federated/coordinator.py`) with an HTTP adapter.

### Contract

- One `HospitalUpdate` per hospital per round: model kind, schema hash, feature
  count, coefficients, intercept, local row/class counts, optional aggregate
  metrics, timestamp.
- Every model forbids unknown fields, so patient-level or free-text data cannot
  be added to a request without a 422.
- Coefficients and intercept must be finite; array length must equal
  `n_features`; class counts must sum to `n_train_rows`; timestamps must be
  timezone-aware.
- Hospital identity is a salted pseudonym (`h-` + 16 hex). It prevents the
  coordinator from accumulating site names and detects duplicates; it is not
  authentication.

### Coordinator

- A round is open until it is aggregated. Updates after that are refused.
- The first update fixes the schema; later updates must match.
- At least three hospitals must contribute before an aggregate is released.
- The global model is weighted by local row counts; metrics by `n_evaluated`.
- Released class counts below ten are suppressed, and metrics are withheld when
  too few sites report them. Suppression is explicit (`null` plus a reason).
- State is in memory only. The service has no auth, no TLS, no persistence, and
  says so at `/federated/health`.

### Why restrict to logistic regression

FedAvg needs a parameter vector whose ordering is defined. Logistic regression
has one; a random forest does not have a comparable vector. The contract names
the model kind and stays explicit rather than accepting an opaque blob that
cannot be validated. The clinical random forest remains unchanged and is not
part of this path.

## Consequences

- Hospital integration now has a concrete, testable envelope. A client cannot
  accidentally send raw rows in a "metadata" field.
- The coordinator's release rules are code, not prose: quorum, schema
  consistency, duplicate rejection, weighted arithmetic and small-cell
  suppression are covered by tests.
- This is **not** a private federation. Exact parameters are visible to the
  coordinator, there is no DP or secure aggregation, and there is no
  authentication. The protocol document lists these as blockers for real data.
- The in-memory store means a restart loses an open round; durability is a
  separate decision.
- The simulation and the protocol are documented as different things, so the
  existing 98.75% FedAvg number is not presented as a deployment result.

## Alternatives considered

- **Use Flower's network transport directly.** Rejected for this step: it would
  bind the contract to a framework's serialization and leave the release rules
  implicit. The coordinator can later sit behind or alongside Flower.
- **Average random forests by averaging tree outputs.** Rejected: that is not
  FedAvg and not the model that is served; it would make the federated result
  incomparable to the centralized baseline.
- **Release immediately with one hospital.** Rejected: a one-site "aggregate"
  is that site's model with extra steps and defeats the point of a quorum.
- **Store updates on disk for durability.** Deferred: a durable store needs
  access control and an audit policy first; adding an unprotected file of exact
  parameters would create a new privacy surface.
- **Add noise now to claim differential privacy.** Rejected: an uncalibrated
  noise term is not a privacy guarantee. DP needs a stated mechanism, budget
  and threat model.
