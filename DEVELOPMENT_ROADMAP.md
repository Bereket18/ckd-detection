# DEVELOPMENT ROADMAP — EthioCKD-Agent

**Status:** PLANNED.
**Planning assumptions:** one to three engineers, CPU-only development, no clinical data yet, no institutional partnership signed, and a hard requirement that safety fixes precede feature work. Dates are deliberately expressed as relative durations, not calendar promises.

---

## 1. Sequencing principle

The roadmap is ordered by **risk retirement**, not by demo appeal:

1. Stop the system from producing confident nonsense.
2. Make the evidence honest (calibration, external validation path).
3. Make the backend reproducible and operable.
4. Build a small patient experience on top of a safe contract.
5. Add clinician workflow and a supervised pilot.
6. Only then invest in federated/multimodal research and institutional integration.

A frontend built before Phase 0 would simply expose the all-null HIGH bug more attractively.

```mermaid
flowchart LR
    P0["Phase 0<br/>Safety & truth<br/>2–3 weeks"] --> P1["Phase 1<br/>Reproducible backend<br/>3–5 weeks"]
    P1 --> P2["Phase 2<br/>Patient MVP<br/>6–8 weeks"]
    P2 --> P3["Phase 3<br/>Clinician workflow<br/>6–8 weeks"]
    P3 --> P4["Phase 4<br/>Supervised pilot<br/>3–6 months"]
    P4 --> P5["Phase 5<br/>Research & institutional<br/>6–18 months"]

    P0 -.-> R1["External validation track<br/>runs in parallel once data arrives"]
    P1 -.-> R2["Model manifest / registry"]
    P3 -.-> R3["Fairness / calibration study"]
    P5 -.-> R4["Federated DP / paired multimodal"]
```

---

## 2. Phase 0 — Safety and truth

**Duration:** 2–3 weeks.
**Objective:** make it impossible to obtain a risk band from insufficient evidence, and make the score's meaning explicit.
**Implementation status (2026-12-03):** evidence policy (1.1), API contract tests (1.2) and post-hoc calibration (1.3) are implemented and covered by the suite. Clinical sign-off on the core panel, probability display and calibration policy remains outstanding, so Phase 0 is not closed.

### Features
- Minimum-evidence guard and abstention (Feature 1.1).
- API contract tests (Feature 1.2).
- Calibration or explicit relabeling (Feature 1.3).
- Correct the live documentation drift around test counts and imaging epochs.

### Engineering tasks
1. Define a draft core panel and maximum imputation fraction with a clinician reviewer; record the decision as an ADR.
2. Implement `EvidencePolicy` in the service layer, not the route, so CLI and batch inherit it.
3. Extend `PredictionResponse` with `status`, `evidence`, and `abstention_reason`; keep backward compatibility for one release.
4. Return no band for `insufficient_data`; for `low_evidence`, cap the band at MODERATE and state why.
5. Add `httpx`/`httpx2` and API tests for 0/24, 1/24, half-missing, core-complete, malformed, out-of-range, batch CSV/JSON.
6. Calibrate on a validation split carved from training; compare Brier and reliability; store the calibrator.
7. Update CLI and batch output to show evidence status.
8. Update `MODEL_CARD.md`, `README.md`, and `/model` limitations.

### Dependencies
- Clinical reviewer available for the core-panel decision.
- Current suite (399 tests) green.

### Risks
| Risk | Mitigation |
|---|---|
| Clinical reviewer unavailable | Use a conservative draft policy, label it provisional, and do not deploy |
| Calibration reduces recall below the project gate | Report the trade-off; do not silently keep the old model |
| Contract change breaks an unknown consumer | Version the response; keep the old fields for one release |

### Acceptance criteria
- All-null and one-field inputs return `insufficient_data` with no band.
- A core-complete row returns a band and an evidence summary.
- API tests exist for every endpoint and every abstention path.
- `p_ckd` is either calibrated with a reported reliability/Brier comparison or renamed and relabelled everywhere.
- `pytest` passes; API tests pass; docs contain no contradictory test counts.

### Testing
- Unit: policy thresholds, boundary rows, imputation counting.
- API: all endpoints, validation, abstention, batch.
- Regression: existing 399 tests.
- Manual: CLI with all-unknown answers; verify refusal.

### Documentation
- ADR: evidence policy and core panel.
- Updated model card, README, technical debt register.
- API changelog entry.

### Complexity
**M.** The code is small; the clinical agreement and the contract change are the hard parts.

### Definition of Done
A reviewer can run the API, submit an empty form, and receive an explicit refusal with missing fields — never a HIGH band. The score's meaning is stated in one place and repeated consistently.

---

## 3. Phase 1 — Reproducible backend and deployment baseline

**Duration:** 3–5 weeks.
**Objective:** a clean checkout can build the artifacts, verify them, and run the service in a reproducible container.
**Implementation status (2026-12-10):** the reproducibility gate, the deployment
baseline, the privacy/no-persistence foundation, the auth/role/audit foundation
and the clinician review packet are done —
`scripts/bootstrap_artifacts.py`, `scripts/verify_bundle.py`, the per-bundle
manifest, tamper tests, clean-checkout CI, a CPU-only read-only image,
`/health/live` + `/health/ready`, request IDs, JSON access logs without payloads,
`/metrics`, batch limits, environment-driven CORS, a container job on GitHub
Actions, `PRIVACY_NOTICE.md`, `docs/DATA_RETENTION.md`, `GET /privacy`, tests that
a prediction writes no file, bearer-token roles and an auth audit trail, and a
clinician-gated `POST /review/packet` that keeps abstentions honest. The next
workstream is the clinic batch workflow with an exception queue; OIDC, TLS
termination and a target-host dry run remain before any pilot.

### Features
- Model bundle manifest and reproducibility gate (Feature 1.5).
- Deployment/ops baseline (Feature 1.4).
- Privacy/consent foundation (Feature 1.7), at least the no-persistence and notice parts.
- Structured logs, request IDs, `/metrics`, readiness.

### Engineering tasks
1. Define `saved_models/manifest.json`: code commit, data hash, feature schema, metrics hash, artifact hashes, training command, seed, creation time.
2. Add `scripts/verify_bundle.py` and `scripts/bootstrap_artifacts.py`.
3. Add a CI job that rebuilds from `data/raw/uci_ckd.csv`, verifies the manifest, and smoke-tests serving.
4. Add a Dockerfile (CPU only), Compose file, and Caddy/Nginx config with TLS/security headers.
5. Split liveness and readiness; readiness probes a tiny inference + SHAP call.
6. Add JSON logs without payloads and `X-Request-ID`.
7. Add `/metrics` counters: requests, errors, abstentions, latency, model version.
8. Write the privacy notice and data-retention policy; default to no clinical payload persistence. **Done:** `PRIVACY_NOTICE.md`, `docs/DATA_RETENTION.md`, `GET /privacy`, and write-watcher tests; consent and deletion still open under TD-24.
9. Make CORS environment-configurable; default to no cross-origin.
10. Remove the hardcoded `C:\Temp` path from the federated runner (portability, even though it is research-only).

### Dependencies
- Phase 0 contract.
- A target host or VM for a dry-run deployment.

### Risks
| Risk | Mitigation |
|---|---|
| Docker unavailable on the dev machine | Build in CI; test the image on a Linux runner |
| Model rebuild is slow | Cache dependencies; keep the UCI dataset small; separate the rebuild job |
| Privacy policy becomes legal boilerplate | Write plain language; have it reviewed; keep it short |

### Acceptance criteria
- `docker compose up` serves `/health` and `/predict`.
- A clean checkout can run `bootstrap_artifacts` and then the API without manual steps.
- The bundle verifier detects a corrupted artifact.
- Logs contain request IDs but no patient values.
- Readiness fails when the model is missing.

### Testing
- Container smoke test in CI.
- Bundle tamper test.
- Log-redaction test.
- Restore-from-backup test (manual).

### Documentation
- Runbook: start, stop, backup, restore, rotate secrets.
- ADR: bundle manifest format.
- Updated README quick start.

### Complexity
**M–L.**

### Definition of Done
A new engineer can clone the repo, run two commands, and reach a working API with a verified bundle, without reading the source.

---

## 4. Phase 2 — Patient MVP

**Duration:** 6–8 weeks.
**Objective:** a small, accessible, bilingual patient journey that is honest about evidence and limitations.

### Features
- Thin frontend foundation (Feature 1.6).
- Stepped adaptive intake (Feature 2.1).
- Patient-readable bilingual result (Feature 2.2).
- Education and privacy/limitations pages (part of 2.2 and 1.7).
- Optional printable report (Feature 2.3, patient-facing subset).

### Engineering tasks
1. Build the app shell: skip link, header, main, footer, route table, error boundary.
2. Implement design tokens and a restrained visual system (no gradients/glow/glass).
3. Build the typed fetch wrapper, timeout/abort, error taxonomy, response guard, and projection layer that drops server paths.
4. Generate TypeScript enums/types from OpenAPI; keep only UX rules in Zod.
5. Build the three-step assessment with "I don't know", evidence meter, review/edit.
6. Build the result page: band, meaning, evidence summary, imputation notice, top factors, disclaimer, next steps.
7. Build the "why" page: plain-language factors, limits, and "this is not a diagnosis".
8. Add English/Amharic content dictionary and locale switch; review translations.
9. Add print CSS for a one-page summary.
10. Add Vitest + Testing Library + jest-axe tests for the safety-critical paths.
11. Add a small Playwright suite: complete, low-evidence, error, keyboard-only.

### Dependencies
- Phase 0/1 API contract.
- Clinical/translation review of content.
- Hosting for a staging deployment.

### Risks
| Risk | Mitigation |
|---|---|
| Content is written by engineers and reads like a leaflet | Clinical and patient review; test comprehension |
| Amharic translation changes the safety meaning | Back-translation; preserve "screening, not diagnosis" |
| Frontend grows beyond scope | Hard route list; no charts, no state library, no analytics |
| Low-bandwidth users cannot load the bundle | Measure bundle size; add a lightweight path only if needed |

### Acceptance criteria
- A keyboard-only user can complete the assessment and reach the result.
- Screen-reader landmarks and focus order are correct.
- A low-evidence submission explains what is missing and shows no band.
- The result never displays a bare percentage without the calibration caveat.
- Every page has a title, a main landmark, and a skip link.
- The bundle is under an agreed size budget.
- The Playwright suite passes against staging.

### Testing
- Unit/component: form steps, guards, redaction, copy selection.
- A11y: axe + manual keyboard + one screen-reader pass.
- E2E: complete, low-evidence, API failure, report.
- Content: review checklist for every number and claim.

### Documentation
- IA and route map.
- Content style guide (no advice, no fake stats, no AI aesthetics).
- Accessibility statement.
- Privacy notice.

### Complexity
**L.**

### Definition of Done
A patient can complete a screening on a phone, understand what the result does and does not mean, and knows what to do next — without encountering a diagnostic claim or a fabricated statistic.

---

## 5. Phase 3 — Clinician workflow and supervised pilot readiness

**Duration:** 6–8 weeks.
**Objective:** make the output usable in a clinic without turning it into a diagnosis, and prepare a small supervised pilot.

### Features
- Clinician review packet (Feature 2.3).
- Clinic batch workflow with exception queue (Feature 2.4).
- Optional follow-up (Feature 2.6), if governance approves.
- Auth/roles for clinician routes (part of TD-02).
- Operational monitoring and incident process.

### Engineering tasks
1. Add OIDC/session auth for clinician/report routes; keep patient routes separate.
2. Build the one-page packet with values, missing fields, band, drivers, model version, limitations, and follow-up category.
3. Build CSV upload with `DatasetSpec` mapping, row limits, and `ok`/`low_evidence`/`invalid` separation.
4. Add an exception report and a downloadable scored CSV.
5. Add audit events (who accessed what, when) without payloads.
6. Add retention/deletion jobs if follow-up is enabled.
7. Add dashboards/alerts for 5xx, latency, abstention rate, and model version.
8. Write the pilot protocol: eligibility, consent, escalation, adverse events, data flow.
9. Train clinic staff on the tool and its limits.

### Dependencies
- Clinical partner and ethics/regulatory review.
- Phase 2 frontend and Phase 1 deployment.
- Data-use agreement.

### Risks
| Risk | Mitigation |
|---|---|
| Clinicians treat the band as a diagnosis | Explicit labels, training, packet wording, audit |
| Batch upload contains identifiable data | Local processing, no persistence, retention policy, access control |
| Alert fatigue | Few, actionable alerts only |
| Pilot scope expands into deployment | Written protocol and stop criteria |

### Acceptance criteria
- Clinician routes require auth and are audited.
- The packet contains no diagnostic or prescriptive language.
- Batch rows below the evidence threshold are flagged, not scored with a band.
- A clinician can review a packet in under two minutes in usability testing.
- Incident and rollback procedures are documented and rehearsed.

### Testing
- Auth/role tests.
- Report rendering tests (including missing data).
- Batch limit and malformed CSV tests.
- Usability sessions with 3–5 clinicians.
- Rollback drill.

### Documentation
- Pilot protocol.
- Clinician user guide.
- Incident response and rollback runbook.
- Data-flow diagram and privacy impact assessment.

### Complexity
**L–XL.**

### Definition of Done
A supervised pilot can run with defined eligibility, consent, escalation, audit, and stop criteria — and no one describes the output as a diagnosis.

---

## 6. Phase 4 — Supervised pilot and external validation

**Duration:** 3–6 months.
**Objective:** measure real-world comprehension, workflow fit, and model behaviour on the target population.

### Features
- External validation on St. Paul's / Ethiopian data (Feature 3.1).
- Fairness and distribution-shift evaluation (Feature 3.2).
- Conformal/uncertainty-aware referral (Feature 3.3), if justified.
- Comprehension and follow-through study.

### Engineering tasks
1. Implement the real `DatasetSpec` mapping once data arrives; freeze the model.
2. Run a single pre-registered external evaluation; report discrimination, calibration, subgroups, decision curves.
3. Instrument the pilot for comprehension, completion, follow-through, and adverse events — with consent and minimal data.
4. Analyse false reassurance and false alarm cases; interview users.
5. Publish an honest report, including negative findings.
6. Decide whether the model is fit for the target setting; be willing to stop.

### Dependencies
- Data-use agreement and ethics approval.
- Phase 3 pilot infrastructure.
- Statistical analysis plan.

### Risks
| Risk | Mitigation |
|---|---|
| External performance collapses | Pre-register the evaluation; report it; do not tune on the external set |
| Small pilot sample | Define feasibility, not efficacy; avoid overclaiming |
| Follow-up data is missing | Treat as an outcome, not a failure to hide |
| Pressure to declare success | Publish the protocol and the negative-result path in advance |

### Acceptance criteria
- External metrics are reported with CIs and calibration, separate from internal metrics.
- Subgroup results are reported where data allows.
- The pilot report states what was learned, including harms and non-use.
- A go/no-go decision is documented against pre-registered criteria.

### Testing
- Frozen-bundle evaluation script.
- Statistical analysis reproducibility.
- Data-quality checks.
- Pilot data-flow audit.

### Documentation
- External validation report.
- Pilot evaluation report.
- Updated model card and datasheet.
- Go/no-go memo.

### Complexity
**XL.**

### Definition of Done
The project can state, with evidence, whether the tool works in the target setting — and can stop if it does not.

---

## 7. Phase 5 — Research and institutional horizon

**Duration:** 6–18 months, dependent on partnerships.
**Objective:** pursue the research questions that are worth pursuing, without compromising the patient path.

### Features
- Federated simulation with DP/secure aggregation/non-IID (Feature 3.4).
- Real paired multimodal study (Feature 3.5).
- XAI faithfulness and comprehension study (Feature 3.6).
- EHR/FHIR integration (Feature 4.1).
- Multi-site federated deployment (Feature 4.2).
- Clinical validation/regulatory pathway (Feature 4.3).
- Amharic voice/IVR and CHW mode (Feature 4.4).
- Aggregate registry (Feature 4.5).

**Implementation status (2026-12-08):** the versioned update contract and a
three-hospital quorum coordinator exist (ADR 0004). They are a protocol
prototype: unauthenticated, in memory, no DP, no secure aggregation, never run
between real machines. The DP/secure-aggregation/non-IID work and any
multi-site deployment remain open.

### Engineering tasks
Only after a partnership, governance, and a specific research question exist. Do not start with the technology.

### Dependencies
Institutional agreements, ethics, funding, data, and clinical champions.

### Risks
Technology-first research that produces demos but no knowledge; mitigate with pre-registered questions and a publish-negative-results commitment.

### Acceptance criteria
Each project has a protocol, a data-governance agreement, a pre-registered analysis, and a dissemination plan.

### Complexity
**XL.**

### Definition of Done
A study produces a defensible answer to a question that matters, with data and code available under the agreed governance.

---

## 8. Cross-phase workstreams

| Workstream | Cadence | Owner |
|---|---|---|
| Clinical review | Every phase gate | Clinical lead |
| Privacy/ethics | Phase 0, 3, 4 | Governance lead |
| Documentation reconciliation | Every PR | Engineering |
| Dependency/security review | Quarterly | Engineering |
| Model card regeneration | Every artifact change | ML |
| Accessibility audit | Phase 2, 3, 4 | Frontend + users |
| Incident/rollback drill | Phase 3, then twice a year | Operations |

---

## 9. What would change this roadmap

- If the Ethiopian dataset arrives early, Phase 4's validation moves earlier and may change the model entirely.
- If clinical review says the 24-feature panel is unusable in the target setting, Phase 2 must be redesigned around available data.
- If the target users are CHWs rather than patients, the language, flow, and training change.
- If no clinical partner can be secured, the project should stay a research/engineering portfolio and stop making clinical-relevance claims.

---

## 10. Definition of done for the roadmap as a whole

The roadmap is complete when:

1. The system refuses to score without sufficient evidence.
2. The score's meaning is calibrated or explicitly non-probabilistic.
3. A clean checkout reproduces the model and runs the service.
4. A patient can complete a bilingual, accessible assessment and understand the limits.
5. A clinician can review a packet without seeing a diagnosis.
6. External validation has been attempted and reported honestly.
7. The project can state what it does not know.
