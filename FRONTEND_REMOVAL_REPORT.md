# FRONTEND REMOVAL REPORT — ckd-frontend v1

**Removal date:** 2026-11-28
**Branch:** `chore/remove-legacy-frontend`
**Removal commit:** `3fcdf3d` (`chore(frontend): remove legacy web application and archive v1 specs`)
**Base commit:** `3ae6c3c` on `main`
**Status:** COMPLETE. Backend preserved and re-verified. No history rewrite. No force-push.

---

## Scope at a glance

```mermaid
flowchart TB
    subgraph REMOVED["Removed"]
        FE["ckd-frontend/<br/>135 tracked files"]
        CI["frontend.yml"]
        NM["root node_modules/.vite"]
        IG["frontend-only .gitignore rules"]
    end

    subgraph ARCHIVED["Archived, not destroyed"]
        PLAN["FRONTEND_PLAN.md"]
        ARCH["FRONTEND_ARCHITECTURE.md"]
        TEST["FRONTEND_TEST_PLAN.md"]
        REC["FRONTEND_REQUIREMENTS_RECONCILIATION.md"]
    end

    subgraph KEPT["Preserved and re-verified"]
        API["api/"]
        SRC["src/"]
        TESTS["tests/ — 242 passed"]
        DATA["data/ + saved_models/"]
        DOCS["AUDIT.md, MODEL_CARD.md, notebooks"]
    end

    FE --> ARCHIVED
    CI --> KEPT
    NM --> KEPT
    IG --> KEPT
    API --> TESTS
    SRC --> TESTS
```

## 1. Executive summary

The legacy React application under `ckd-frontend/` was removed from the working tree and from Git tracking, together with its dedicated CI workflow and frontend-only ignore rules. The application's four specification documents were **archived, not destroyed**, under `docs/archive/frontend-v1/`.

The backend does not depend on the frontend. Before removal, the backend suite passed **242 tests**. After removal, the same suite passed **242 tests** again. The API was smoke-tested live before and after the removal with all four endpoints working. No backend source, ML code, dataset, model artifact, test, API contract, or research document was deleted.

The removed frontend was not low quality. It passed **513 Vitest tests**, strict TypeScript, and zero-warning ESLint immediately before removal. It was removed as a **scope decision** to reset the project to a backend-first baseline before designing a smaller replacement.

---

## 2. Why the frontend was removed

The audit found that the frontend was technically strong but operationally oversized for the current product:

- 135 tracked files for a four-endpoint API with no authentication, no persistence, and an unresolved all-null safety bug.
- 513 tests across 21 suites, including charts and research pages that were not part of the core patient journey.
- Dependencies (TanStack Query, Recharts, a large component surface) that added maintenance cost without a matching user need.
- A frontend that could present a HIGH-risk result built from 24 imputed fields more attractively than the backend's safety warranted.

The brief required removal before any replacement work. The removal is a reset, not a verdict on the engineering.

---

## 3. Deletion scope (exact)

### 3.1 Deleted from Git and disk

| Path | Tracked files | Size | Notes |
|---|---|---|---|
| `ckd-frontend/` | **135** | **921,980 bytes tracked**; **238.1 MB on disk** including ignored `node_modules/` and `dist/` | Entire application |
| `.github/workflows/frontend.yml` | 1 | ~2 KB | Frontend-only CI |
| root `node_modules/.vite/` | 0 | ~0 MB | Stray ignored Vite cache; no root `package.json` existed |
| root `.gitignore` frontend block | — | lines 31–47 | `node_modules/`, `ckd-frontend/*`, frontend env/log rules |

The 238.1 MB on-disk figure includes dependencies and build output that were never tracked. The tracked deletion is 0.9 MB; the disk reclaim is much larger.

### 3.2 Archived, not deleted

| Original path | New path | Size |
|---|---|---|
| `FRONTEND_PLAN.md` | `docs/archive/frontend-v1/FRONTEND_PLAN.md` | 63,444 bytes |
| `FRONTEND_ARCHITECTURE.md` | `docs/archive/frontend-v1/FRONTEND_ARCHITECTURE.md` | 119,852 bytes |
| `FRONTEND_TEST_PLAN.md` | `docs/archive/frontend-v1/FRONTEND_TEST_PLAN.md` | 64,298 bytes |
| `FRONTEND_REQUIREMENTS_RECONCILIATION.md` | `docs/archive/frontend-v1/FRONTEND_REQUIREMENTS_RECONCILIATION.md` | 17,322 bytes |

A new `docs/archive/frontend-v1/README.md` explains the removal, the preserved evidence, and the reading warning about dead links. The older IDE specification remains at `docs/archive/frontend-spec/`; its README now points at the v1 archive and the removal report.

### 3.3 Updated (not deleted)

| File | Change |
|---|---|
| `README.md` | Removed frontend badge, frontend capability section, quick-start, project-tree entry, and doc-index links; added frontend status, the all-null limitation, and links to the new audit/architecture documents |
| `REPOSITORY_GOVERNANCE.md` | One CI workflow instead of two; removed Node/frontend dependency rules; updated authoritative-docs table, test count, and "what is in main" |
| `.github/pull_request_template.md` | Removed the frontend-specific CI checkbox |
| `src/services/clinical_prediction.py` | Removed a comment reference to `FRONTEND_PLAN.md` |
| `src/agent/chatbot.py` | Corrected a docstring that claimed there was no backend API |
| `docs/archive/frontend-spec/README.md` | Repointed links to the v1 archive; added a second-order archive note |
| `.gitignore` | Removed frontend-only rules; kept Python, data, model, MLflow, `.kiro`, and OS rules |

### 3.4 Preserved without modification

- `api/**` — all FastAPI routes, schemas, dependencies.
- `src/**` — data, models, explain, federated, agent, services.
- `tests/**` — all 242 tests.
- `scripts/**` — all training, prediction, and model-card scripts.
- `config.py`, `Makefile`, `setup.ps1`, requirements files.
- `data/raw/uci_ckd.csv` and the local (gitignored) CT datasets.
- `saved_models/**` — model, preprocessor, SHAP background, imaging/fusion artifacts, metrics, history.
- `MODEL_CARD.md`, `AUDIT.md`, `GITHUB_REPOSITORY_AUDIT.md`, `notebooks/**`, `docs/archive/frontend-spec/**`.
- All Git branches and tags; the removal is a normal commit on a new branch.
- `github.md` (untracked user file) — not touched.

---

## 4. Backend independence evidence

### 4.1 Static search

Before removal, the following were searched for frontend coupling:

```powershell
git grep -n -i -E 'ckd-frontend|FRONTEND|frontend|VITE_|vitest|react|node_modules' -- api tests scripts src
```

Results:
- `api/`: no matches.
- `tests/`: no matches.
- `scripts/`: no matches.
- `src/`: two comment/docstring references only (`clinical_prediction.py`, `chatbot.py`), both corrected.

No backend module imports frontend code, reads a frontend file, or depends on a Node runtime.

### 4.2 CI independence

- `.github/workflows/tests.yml` installs Python only and runs `pytest -v`.
- `.github/workflows/frontend.yml` was the only Node workflow and was deleted.
- The backend workflow was not modified.

### 4.3 Runtime independence

The API was started with `venv\Scripts\python.exe -m uvicorn api.main:app` after the frontend directory was gone. It served:

| Endpoint | Result |
|---|---|
| `GET /health` | 200, model/preprocessor/SHAP ready, 24 features |
| `GET /model` | 200, `random_forest`, version `e2efbaa03e21` |
| `GET /openapi.json` | 200, four paths |
| `POST /predict` | 200 with a complete row |
| `POST /predict` with `age=999` | 422 validation error |

No Node process was running.

---

## 5. Verification results

### 5.1 Before removal

| Check | Result |
|---|---|
| Backend tests | **242 passed**, 3 warnings, 38.42s |
| Backend collection | 242 tests |
| Frontend tests | **513 passed**, 21 files, 65.65s |
| Frontend typecheck | `tsc --noEmit` exit 0 |
| Frontend lint | `eslint . --max-warnings=0` exit 0 |
| Live API smoke | 200 on health/model/predict; 422 on out-of-range |

### 5.2 After removal

| Check | Result |
|---|---|
| Backend tests | **242 passed**, 3 warnings, 25.46s |
| Backend collection | 242 tests |
| Live API smoke | 200 on health/model/predict; 422 on out-of-range |
| Frontend paths | `Test-Path ckd-frontend` → False; `frontend.yml` → False; root `node_modules` → False |
| Git status | only the intended changes plus untracked `github.md` |

**Conclusion:** the backend is preserved and independent. The test count is identical before and after.

---

## 6. What was discovered during removal

These are recorded here because they affect the replacement and the audit:

1. **All-null HIGH (P0).** Empty input produces `ckd`, 0.736, HIGH, 24 imputations. This is not caused by the frontend; it is a backend safety gap.
2. **No API tests.** The removed frontend was the only contract-level guard. The backend has no `tests/test_api.py`.
3. **`TestClient` unavailable.** `starlette.testclient` requires `httpx2`, which is not in requirements; the audit used a live uvicorn + `requests`.
4. **CORS is pinned to `localhost:5173`.** The removed frontend's port remains in `api/main.py`; harmless but stale.
5. **Documentation drift.** README said 134 and 242 tests in different places; imaging was described as 3 epochs while the script uses 8; governance said 475 tests. Current live docs were corrected where they were part of this removal; the imaging epoch claim is recorded as debt.
6. **Duplicate CT dataset copies.** `kidney_ct/` and `kidney_ct_flat/` each hold ~12,446 images.
7. **Artifacts are gitignored.** The API cannot start on a clean checkout without training.
8. **The frontend had genuinely reusable patterns.** Contract-violation handling, path projection, a11y tests, bilingual patient copy. They are preserved in the archive and carried into the recommendations.

---

## 7. Risks introduced or accepted

| Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|
| No web UI until the replacement ships | Certain | Medium | CLI and API remain; replacement roadmap is explicit |
| Dead links inside archived specs | Certain | Low | Archive README warns readers; historical content is frozen |
| CORS points at a dead port | Certain | Low | Configurable CORS is a Phase 1 task |
| A future developer re-adds a frontend without safety gates | Medium | High | Roadmap makes Phase 0 a prerequisite; PR template and governance updated |
| Lost institutional knowledge from the frontend | Low | Medium | Specs, architecture, test plan, and reconciliation are archived |
| Removal breaks an undocumented consumer | Low | Medium | Static search found none; API contract unchanged; smoke test passed |

---

## 8. Rollback procedure

The removal is a normal commit; nothing was rewritten. To restore the frontend exactly as it was:

```powershell
git checkout main
git checkout -b restore/legacy-frontend
git revert 3fcdf3d
# or, to inspect without reverting:
git show 3fcdf3d^:ckd-frontend/package.json
```

Then reinstall dependencies and run the frontend gates:

```powershell
cd ckd-frontend
npm ci
npx tsc --noEmit -p tsconfig.app.json
npx eslint . --max-warnings=0
npx vitest run
```

Do **not** force-push or rebase shared history to undo this. The archived documents remain valid even if the code is restored.

---

## 9. Deleted / preserved / discovered / recommended lists

### 9.1 Deleted

- `ckd-frontend/` — 135 tracked files.
- `.github/workflows/frontend.yml`.
- Root `node_modules/.vite/` stray cache.
- Root `.gitignore` frontend-specific block.
- Live frontend claims in `README.md`, `REPOSITORY_GOVERNANCE.md`, and the PR template.

### 9.2 Preserved

- All backend code (`api/`, `src/`, `config.py`).
- All ML pipelines and research modules.
- All 242 tests.
- All scripts.
- `data/raw/uci_ckd.csv` and local datasets.
- All `saved_models/` artifacts and metrics.
- `MODEL_CARD.md`, `AUDIT.md`, `GITHUB_REPOSITORY_AUDIT.md`, notebooks.
- Frontend v1 specifications, archived under `docs/archive/frontend-v1/`.
- Git history, branches, tags.

### 9.3 Discovered

- The all-null HIGH safety bug.
- Missing API test coverage and the unavailable `TestClient`.
- Stale CORS origin.
- Documentation drift (test counts, imaging epochs, governance count).
- Duplicate CT dataset copies.
- The clean-checkout artifact gap.

### 9.4 Recommended

- Fix the evidence policy before any UI work.
- Add API contract tests and calibration.
- Build a smaller frontend from the proposed architecture.
- Keep the archived patterns (accessibility, path redaction, bilingual copy) and drop the oversized dependencies.
- Follow the phased roadmap; do not rebuild the old surface.

---

## 10. Final state

- The repository ships a CLI agent and a FastAPI service, no web frontend.
- Backend tests: **242 passed**.
- Frontend v1 is preserved as specifications and Git history, not as a shipped product.
- The removal is documented, reversible, and isolated on `chore/remove-legacy-frontend`.
- No force-push or history rewrite occurred.
