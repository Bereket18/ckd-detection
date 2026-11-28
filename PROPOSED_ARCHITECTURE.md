# PROPOSED ARCHITECTURE — EthioCKD-Agent v2

**Status:** PLANNED. Nothing in this document is implemented.
**Purpose:** define a replacement architecture that is smaller than the removed frontend, safer than the current API, and honest about what can be validated with the available data and hardware.

**Evidence labels:** PLANNED (proposal), VERIFIED (current fact used as an input), PROVISIONAL (current result that constrains the design), HISTORICAL (removed component).

---

## 1. Design position

The project does **not** need microservices, Kubernetes, a graph database, a vector database, an LLM gateway, or a real-time streaming platform. It needs:

1. A safe backend that refuses to score when it has too little evidence.
2. A small, accessible patient frontend with a short assessment and a readable result.
3. A clinician-facing review/report path that does not pretend to diagnose.
4. Reproducible artifacts and a deployment that one person can operate on one machine.
5. A research track that is explicitly separated from the patient product.

The proposed architecture is a **modular monolith**: one FastAPI service, one static frontend build, one model bundle, one optional SQLite database for local audit/consent, and one reverse proxy. Everything else is a research script or a future integration.

---

## 2. Proposed system context

```mermaid
flowchart TB
    subgraph USERS["Users"]
        PAT["Patient / community health worker"]
        CLIN["Clinician / reviewer"]
        RES["Researcher / developer"]
    end

    subgraph EDGE["Edge"]
        PROXY["Caddy / Nginx<br/>TLS, security headers, rate limit"]
    end

    subgraph APP["Single deployable application"]
        WEB["Static frontend bundle<br/>React + Vite"]
        API["FastAPI /v1<br/>validation, safety gates, audit"]
        SVC["Prediction service<br/>tabular + SHAP"]
        SAFE["Evidence policy<br/>minimum-data + abstention"]
        REPORT["Report renderer<br/>HTML/PDF, server-side"]
    end

    subgraph DATA["Local state"]
        MODEL[("Versioned model bundle<br/>model + preprocessor + background + manifest")]
        DB[("SQLite<br/>consent + audit only<br/>no clinical payload by default")]
    end

    subgraph RESEARCH["Offline research"]
        EXT["External validation<br/>St. Paul's data"]
        FED["Flower simulation<br/>DP / secure-agg experiments"]
        MULTI["Paired multimodal study"]
    end

    PAT --> PROXY --> WEB --> API
    CLIN --> PROXY --> API
    API --> SAFE --> SVC
    SVC --> MODEL
    API --> DB
    API --> REPORT
    RES --> API
    RES --> EXT
    RES --> FED
    RES --> MULTI
    EXT -.-> MODEL
```

**Key boundary:** the research track can read a copy of the data and produce candidate model bundles, but only a reviewed, versioned bundle is promoted into `MODEL`. The patient path never imports a research notebook or an unapproved artifact.

---

## 3. Proposed frontend architecture

### 3.1 Evaluation of the removed stack before choosing a replacement

The brief requires evaluating the existing stack rather than defaulting to it.

| Concern | What existed | Assessment | Decision |
|---|---|---|---|
| Framework | React 19 + Vite 8 | Fast, familiar, good offline/PWA fit; the app was already built with it | **Keep the runtime choice, reduce the surface** |
| Language | TypeScript strict | Caught real contract errors; worth the cost | **Keep strict TS** |
| Routing | React Router 7 | Appropriate for 10 static routes | **Keep, but use a flat route table** |
| Server state | TanStack Query | The app has four endpoints and no cache coherence problem; it was overkill | **Drop; use a small typed `fetch` wrapper** |
| Forms | React Hook Form + Zod | Useful for a 24-field stepped form, but two schemas (Zod + Pydantic) can drift | **Keep RHF; generate enums/types from OpenAPI; keep only UX rules in Zod** |
| Charts | Recharts | No chart in the product was clinically necessary; decorative charts are explicitly discouraged | **Drop; use text, bands, and one simple SVG scale** |
| Styling | Tailwind 4 | Fast to build, but utility sprawl can produce the "AI dashboard" look | **Keep a tiny token layer + plain CSS modules; Tailwind optional, not required** |
| Testing | Vitest + Testing Library + jest-axe | Strong; 513 tests was more than the product needed | **Keep Vitest + a11y checks; right-size to ~120–180 tests** |
| Build | Vite | Fine on limited hardware | **Keep** |
| Deployment | Static bundle | No server tier needed | **Serve from the same reverse proxy** |

The removed frontend was not technically weak. It was **larger than the product**. The replacement should preserve its accessibility and contract discipline while deleting its state-management and charting layers.

### 3.2 Proposed frontend modules

```mermaid
flowchart TB
    subgraph SHELL["App shell"]
        HEADER["Header: brand, language, help"]
        MAIN["Main landmark"]
        FOOTER["Footer: privacy, limitations, version"]
        SKIP["Skip to content"]
    end

    subgraph ROUTES["Routes"]
        LAND["/ — landing"]
        HOW["/how-it-works"]
        ASSESS["/assessment"]
        REVIEW["/assessment/review"]
        RESULT["/results/:id?"]
        EXPLAIN["/results/:id/why"]
        LEARN["/learn"]
        REPORT["/report/:id"]
        PRIVACY["/privacy-and-limitations"]
        FOLLOW["/follow-up"]
    end

    subgraph STATE["State"]
        DRAFT["Assessment draft<br/>in-memory + optional sessionStorage"]
        RESULTSTATE["Last result<br/>in-memory; URL id for reload"]
        LOCALE["Language preference<br/>English / Amharic"]
    end

    subgraph DATA["Data boundary"]
        CLIENT["Typed fetch wrapper<br/>timeout, abort, error taxonomy"]
        CONTRACT["Response guard<br/>recognise band, require disclaimer"]
        REDACT["Projection layer<br/>drop server paths, redact free text"]
    end

    SHELL --> ROUTES
    ASSESS --> DRAFT
    REVIEW --> DRAFT
    RESULT --> RESULTSTATE
    RESULT --> CLIENT
    CLIENT --> CONTRACT --> REDACT
    EXPLAIN --> RESULTSTATE
    REPORT --> CLIENT
```

### 3.3 Stack decision

**Recommended:** React 19 + Vite + TypeScript strict + React Router + React Hook Form + native `fetch` + plain CSS with design tokens + Vitest/Testing Library/jest-axe + Playwright for a small end-to-end set.

**Explicitly not included:** TanStack Query, Recharts, a component library, a state-management library, i18n framework (start with a typed dictionary), analytics SDK, chat widget, LLM integration.

**Why not server-rendered HTML/HTMX?** It would reduce JavaScript, but it would move patient interaction into backend templates and split the validation model. The team already has React competence, and the assessment benefits from offline draft and client-side step validation. A future low-bandwidth kiosk mode can be a separate server-rendered route if measurements show the React bundle is too heavy.

### 3.4 Visual and content rules

The replacement must avoid the visual language the brief rejects:

- No gradients, purple/blue "AI" palettes, glow effects, glassmorphism, giant rounded cards, or decorative charts.
- No fake AI indicators ("thinking…", sparkles, confidence meters that are not real).
- No unsubstantiated health statistics ("97% accurate" without the test-set caveat and source).
- Calm, high-contrast, document-like layout; system fonts or one humanist sans; generous whitespace; clear hierarchy.
- One accent colour used for actions and focus, not for decoration.
- Motion only for state transitions that would otherwise be confusing; respect `prefers-reduced-motion`.
- Every number carries its provenance label and a link to the model card.

---

## 4. Proposed backend architecture

### 4.1 Modules

```mermaid
flowchart LR
    subgraph API["api/v1"]
        H["/health"]
        M["/model"]
        P["/predict"]
        B["/predict/batch"]
        R["/report"]
        F["/follow-up"]
    end

    subgraph DOMAIN["Domain"]
        POLICY["EvidencePolicy<br/>minimum fields, max imputation,<br/>abstention reasons"]
        SVC["PredictionService"]
        AUDIT["AuditService<br/>consent, request id, no payload"]
        REPORT["ReportService"]
    end

    subgraph ML["ML"]
        PRE["Preprocessor"]
        MODEL["Model bundle"]
        XAI["Explainer"]
        CAL["Calibrator (future)"]
    end

    subgraph STORE["Storage"]
        SQLITE[("SQLite audit")]
        FILES[("Model bundles")]
    end

    H --> POLICY
    M --> FILES
    P --> POLICY --> SVC
    B --> POLICY --> SVC
    SVC --> PRE --> MODEL --> CAL
    SVC --> XAI
    SVC --> AUDIT --> SQLITE
    R --> REPORT --> SVC
    F --> SQLITE
```

### 4.2 The evidence policy is the most important new module

`EvidencePolicy` runs **before** the model. It answers one question: *is there enough patient-supplied information to justify a screening signal at all?*

Proposed rules (to be validated with clinicians, not invented as clinical truth):

| Rule | Proposed behaviour |
|---|---|
| Required core panel absent | Return `422 insufficient_data` or `200` with `status="insufficient_data"` and no band |
| More than N of 24 fields imputed | Return `status="low_evidence"`, no HIGH band, explicit missing list |
| All fields null | Refuse; never call the model |
| Only demographic fields present | Refuse; demographics alone cannot support a CKD screen |
| Conflicting or impossible values | Reject with field-level errors (Pydantic already does bounds) |
| Batch row below threshold | Mark row `insufficient_data`; do not append a band |

The exact N and the required panel must come from clinical review and a sensitivity analysis, not from convenience. The current all-null HIGH result is the motivating failure.

### 4.3 API changes

- Version the contract at `/v1`; keep `/predict` as a deprecated alias for one release.
- Add `status: "ok" | "insufficient_data" | "low_evidence"`, `evidence: {provided, imputed, required_missing}`, and `abstention_reason`.
- Add `model_version`, `bundle_hash`, `data_provenance`, and `calibration` to `/model`.
- Add `X-Request-ID` and structured JSON logs without payloads.
- Add body-size limits and per-IP/per-session rate limits at the proxy and app.
- Keep `/model` free of filesystem paths.
- Make CORS configurable by environment; default to no cross-origin access.

### 4.4 Persistence

For the patient path, **do not persist clinical payloads by default**. If a follow-up feature is added:

- Store only a consent record, a random session ID, a timestamp, and the minimum follow-up state.
- Do not store free-text, names, phone numbers, or raw lab values unless the consent text and threat model justify it.
- SQLite is enough for a single-site pilot; PostgreSQL only when multi-user concurrency and backup requirements demand it.
- A clinician pilot needs role-based access, audit logs, retention policy, and encryption at rest.

---

## 5. Proposed model and research architecture

```mermaid
flowchart TB
    subgraph SOURCES["Governed data sources"]
        UCI["UCI CKD<br/>400 rows"]
        ETH["St. Paul's / Ethiopian<br/>not yet available"]
        IMG["CKD-relevant imaging<br/>not yet available"]
    end

    subgraph LAB["Offline experimentation"]
        SPLIT["Repeated nested CV"]
        CAL["Calibration<br/>isotonic / Platt"]
        FAIR["Subgroup + fairness"]
        XAI["Faithfulness tests"]
        FED["Federated simulation<br/>DP + secure agg"]
    end

    subgraph GATE["Promotion gate"]
        CARD["Model card + datasheet"]
        REVIEW["Clinical + engineering review"]
        MANIFEST["Signed bundle manifest"]
    end

    subgraph SERVE["Serving"]
        BUNDLE[("Versioned bundle")]
        API["FastAPI"]
    end

    UCI --> SPLIT
    ETH --> SPLIT
    IMG --> LAB
    SPLIT --> CAL --> FAIR --> XAI --> FED
    FED --> CARD --> REVIEW --> MANIFEST --> BUNDLE --> API
```

**Rules**

- No model reaches `SERVE` without a model card, a datasheet, a calibration report, subgroup metrics where data allows, and a reproducibility hash.
- External validation is a **separate** result from internal cross-validation; it is never pooled into one headline number.
- Federated experiments remain simulations until there is a real multi-site agreement and data-governance protocol.
- Multimodal work resumes only with genuinely paired data; synthetic pairing stays a negative-result case study.

---

## 6. Proposed patient screening flow

```mermaid
flowchart TD
    START["Landing<br/>what this is / is not"] --> HOW["How it works<br/>3 steps, 2 minutes"]
    HOW --> CONSENT["Privacy & consent<br/>what is stored, what is not"]
    CONSENT --> STEP1["Step 1: about you<br/>age, blood pressure"]
    STEP1 --> STEP2["Step 2: recent blood/urine results<br/>skip what you don't know"]
    STEP2 --> STEP3["Step 3: symptoms & history"]
    STEP3 --> CHECK{"Enough evidence?"}
    CHECK -->|"no"| LOW["Low-evidence screen<br/>explain what is missing<br/>no risk band"]
    CHECK -->|"yes"| REVIEW["Review answers<br/>edit any field"]
    REVIEW --> SCORE["Score + evidence summary"]
    SCORE --> RESULT["Result<br/>band, plain-language meaning,<br/>imputation notice, disclaimer"]
    RESULT --> WHY["Why this result<br/>top factors + limits"]
    WHY --> NEXT["What to do next<br/>lab follow-up, clinician,<br/>urgent signs"]
    NEXT --> LEARN["Learn<br/>CKD basics, tests, prevention"]
    NEXT --> REPORT["Download/clinic report<br/>optional"]
    NEXT --> FOLLOW["Follow-up<br/>optional reminder, consent"]
    LOW --> LEARN
```

**Flow rules**

- The assessment is **stepped**, not one 24-field wall. Each step shows why the field matters.
- "I don't know" is a first-class answer, not an error; the result shows how many fields were estimated.
- The result never shows a bare percentage without the calibration caveat and the test-set size.
- The "what to do next" content is education and escalation guidance, never a prescription.
- The report is a summary of the conversation, not a diagnosis.
- Follow-up is opt-in and stores the minimum state.

---

## 7. Proposed deployment topology

```mermaid
flowchart TB
    subgraph HOST["Single VM / clinic server (CPU only)"]
        PROXY["Caddy<br/>TLS + headers + rate limit"]
        STATIC["Static files<br/>frontend/dist"]
        APP["uvicorn<br/>FastAPI :8000"]
        VOL1[("model-bundles volume")]
        VOL2[("sqlite volume")]
    end

    subgraph OPS["Operations"]
        BACKUP["Encrypted backup<br/>model + audit"]
        LOGS["Structured logs<br/>no PHI"]
        METRICS["/metrics<br/>latency, errors, abstentions"]
        ALERT["Simple alert<br/>5xx, model missing, disk"]
    end

    USER["Browser"] --> PROXY
    PROXY --> STATIC
    PROXY --> APP
    APP --> VOL1
    APP --> VOL2
    APP --> LOGS
    APP --> METRICS
    VOL1 --> BACKUP
    VOL2 --> BACKUP
    METRICS --> ALERT
```

**Deliberately absent:** Kubernetes, service mesh, Kafka, Redis, a separate inference microservice, a GPU cluster, a feature store.

**Why:** one model, four endpoints, a handful of users. A single container plus a reverse proxy is operable by one person and fits the hardware constraint. Horizontal scaling is a later problem with a different budget.

---

## 8. Security and privacy architecture

```mermaid
flowchart LR
    subgraph TRUST["Trust boundaries"]
        B["Browser<br/>untrusted"]
        P["Reverse proxy<br/>TLS, limits"]
        A["Application<br/>trusted code, untrusted input"]
        D[("Local data<br/>minimised")]
    end

    B -->|"HTTPS only"| P -->|"validated request"| A --> D
    A -->|"no payload logs"| L["Logs"]
    A -->|"hashes only"| M["/model"]
```

**Required controls before any real patient use**

- TLS, HSTS, CSP, `X-Content-Type-Options`, `Referrer-Policy`, frame denial.
- Authentication for clinician/report routes; patient route may be unauthenticated but rate-limited and non-persistent.
- Request-size and rate limits; timeout on SHAP.
- No clinical payloads in logs, traces, or error messages.
- Secrets only in environment variables or a secret manager.
- Dependency and container scanning.
- Backup and restore test for audit data.
- Incident response and data-deletion procedure.
- A written privacy notice in English and Amharic.

**Threat model summary**

| Threat | Control |
|---|---|
| Curious or malicious public caller | Rate limit, no auth on patient path but no persistence, WAF/proxy |
| Clinician account takeover | OIDC, MFA, short sessions, audit |
| Server path disclosure | `/model` returns hashes only; frontend projection layer |
| Prompt injection via free text | No LLM in the patient path; free text is not sent to a model |
| Model extraction | Not preventable; treat the model as non-secret, protect data |
| Re-identification from audit data | Minimise, pseudonymise, retention limit |
| Dependency compromise | Pinned versions, lockfile, scanning, reproducible builds |

---

## 9. Testing architecture

| Layer | Tool | Scope |
|---|---|---|
| Unit | pytest | preprocessing, model, SHAP, policy, dataset specs |
| API contract | pytest + httpx | all endpoints, validation, abstention, error shapes |
| Property/invariant | pytest + Hypothesis (optional) | DFA totality, policy monotonicity |
| Frontend unit | Vitest + Testing Library | form steps, result guards, redaction, a11y |
| End-to-end | Playwright | patient journey, low-evidence path, report |
| Accessibility | axe + manual keyboard/screen-reader | WCAG 2.2 AA target |
| Performance | Locust/k6 (optional) | p95 latency, SHAP timeout |
| Security | dependency scan + ZAP baseline | headers, input handling |
| Model | reproducibility script | rebuild artifact, compare metrics hash |

**Right-sizing:** the removed frontend had 513 tests for a product with no users. The replacement should target roughly 120–180 frontend tests plus a small end-to-end suite, with the depth concentrated on safety and contract behaviour rather than snapshots.

---

## 10. Documentation architecture

| Document | Owner | Update trigger |
|---|---|---|
| `CURRENT_ARCHITECTURE.md` | Engineering | structural change |
| `PROPOSED_ARCHITECTURE.md` | Engineering | design decision |
| `MODEL_CARD.md` | ML | new artifact |
| `TECHNICAL_DEBT.md` | Engineering | new debt or fix |
| `DEVELOPMENT_ROADMAP.md` | Product/engineering | phase change |
| `RESEARCH_AND_METHODOLOGY_REVIEW.md` | Research | new study |
| `FRONTEND_REMOVAL_REPORT.md` | Engineering | historical, frozen |
| ADRs under `docs/adr/` | Engineering | each significant decision |
| OpenAPI schema | Backend | every contract change |

Historical documents (`AUDIT.md`, `GITHUB_REPOSITORY_AUDIT.md`, `docs/archive/`) are not rewritten. They are labelled historical and linked from current docs.

---

## 11. Migration path from the current state

1. **Freeze the current API contract** and add contract tests before changing anything.
2. **Add the evidence policy** and make all-null/partial input abstain. This is the first code change.
3. **Calibrate or relabel** the score; update `/model`, model card, CLI, and report copy together.
4. **Add auth/limits/logging** at the proxy and app.
5. **Build the thin frontend** against the frozen contract, starting with the low-evidence and error paths.
6. **Add the clinician report** only after the patient path is stable.
7. **Resume research** (external validation, fairness, calibration) on a separate track.
8. **Pilot** with a small, supervised group; measure comprehension and false reassurance, not only accuracy.

---

## 12. What would make this architecture wrong

- If external validation shows the 24-feature questionnaire is not usable in the target setting, the frontend flow must be redesigned around the available data, not the model.
- If the target users are community health workers rather than patients, the language and escalation path change substantially.
- If the deployment target has no reliable network, a server-rendered/offline-first variant may beat React; measure before committing.
- If a real EHR integration is required, the persistence and identity design must change before the frontend is built.

These are decision points, not details to discover after launch.
