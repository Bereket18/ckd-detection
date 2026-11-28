# Archived — frontend v1 (removed 2026-11-28)

**Status: HISTORICAL. Nothing in this directory is authoritative, and nothing here should be
implemented as current behaviour.**

This directory preserves the specification, architecture, test plan, and requirements
reconciliation for the first web frontend (`ckd-frontend/`). That application was removed from
`main` on 2026-11-28 because the project is being reset to a backend-first baseline before a
replacement patient experience is designed.

## What was removed

| Item | Evidence |
|---|---|
| `ckd-frontend/` application | 135 tracked files, 921,980 bytes; 238.1 MB on disk including ignored `node_modules/` and `dist/` |
| Frontend CI | `.github/workflows/frontend.yml` |
| Stray root Vite cache | `node_modules/.vite/` (0 MB, ignored) |
| Frontend-only ignore rules | root `.gitignore` lines 31–47 |
| Live documentation references | `README.md`, `REPOSITORY_GOVERNANCE.md`, `.github/pull_request_template.md` |

The application itself passed its own gates immediately before removal: **513 Vitest tests across
21 suites**, `tsc --noEmit` exit 0, and `eslint --max-warnings=0` exit 0. Those results are
recorded as pre-removal evidence, not as a claim that the current repository ships a frontend.

## What is preserved

| Document | Original role |
|---|---|
| [`FRONTEND_PLAN.md`](FRONTEND_PLAN.md) | Authoritative requirements for frontend v1 |
| [`FRONTEND_ARCHITECTURE.md`](FRONTEND_ARCHITECTURE.md) | Design, routes, data flow, ADRs |
| [`FRONTEND_TEST_PLAN.md`](FRONTEND_TEST_PLAN.md) | Test matrix and CI specification |
| [`FRONTEND_REQUIREMENTS_RECONCILIATION.md`](FRONTEND_REQUIREMENTS_RECONCILIATION.md) | Record of how the original IDE spec was reconciled with the backend |

The earlier IDE-generated specification remains at
[`docs/archive/frontend-spec/`](../frontend-spec/). It is the pre-v1 historical layer.

## Why these files were kept

The removal brief required documentation and research context to be preserved, and the v1 frontend
contains genuinely reusable work: accessibility patterns, the four-layer defence against rendering
server filesystem paths, patient-readable result copy in English and Amharic, contract-violation
handling, and a large test matrix. Deleting the code does not make those lessons worthless.

## What replaced it

No frontend currently ships. The current-state and forward-looking documents are:

- [`FRONTEND_REMOVAL_REPORT.md`](../../../FRONTEND_REMOVAL_REPORT.md) — exact removal scope, evidence, rollback
- [`PROPOSED_ARCHITECTURE.md`](../../../PROPOSED_ARCHITECTURE.md) — proposed replacement architecture
- [`FEATURE_RECOMMENDATIONS.md`](../../../FEATURE_RECOMMENDATIONS.md) — prioritised feature set
- [`DEVELOPMENT_ROADMAP.md`](../../../DEVELOPMENT_ROADMAP.md) — phased delivery plan
- [`CURRENT_ARCHITECTURE.md`](../../../CURRENT_ARCHITECTURE.md) — what the repository actually contains now

## Reading warning

Relative links inside these archived documents point at `ckd-frontend/...` paths that no longer
exist. They are retained unchanged so the historical record stays intact. Use the current-state
documents above for anything actionable.
