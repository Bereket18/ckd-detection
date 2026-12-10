# Repository Governance

**Project:** EthioCKD-Agent
**Repository:** https://github.com/Bereket18/ckd-detection
**Established:** 2026-09-04

This document is the single source of conventions for all future development.
Every rule here has a reason. Where the reason is non-obvious, it is stated.

---

## Table of Contents

- [Branches](#branches)
- [Commits](#commits)
- [Pull requests](#pull-requests)
- [CI](#ci)
- [Secrets and environment variables](#secrets-and-environment-variables)
- [Documentation](#documentation)
- [Dependencies](#dependencies)
- [What is in main](#what-is-in-main)
- [What never goes in main](#what-never-goes-in-main)
- [Research integrity rules](#research-integrity-rules)

---

## Branches

### Naming convention

| Prefix | Use |
|---|---|
| `feat/` | New capability |
| `fix/` | Bug fix |
| `refactor/` | Internal restructuring with no behaviour change |
| `docs/` | Documentation only |
| `test/` | Test additions or corrections |
| `ci/` | Workflow changes |
| `chore/` | Dependency bumps, gitignore, tooling, cleanup |
| `research/` | Exploratory work that may not merge |

One purpose per branch. A branch that fixes a bug and updates the README is two commits on one branch, not two branches — but a branch that fixes a bug *and* adds a new feature should be split.

### Lifecycle

```
git checkout main && git pull
git checkout -b feat/my-feature
# implement, test, commit
git push -u origin feat/my-feature
# open PR → CI passes → merge → delete branch
```

Delete branches after merge. GitHub's "Delete branch" button on a merged PR does this in one click.

### Protected branch

`main` is the stable branch. Direct pushes to `main` are discouraged after the initial sprint history. All new work arrives through PRs.

---

## Commits

This project uses [Conventional Commits](https://www.conventionalcommits.org/).

### Format

```
<type>(<scope>): <short description in imperative mood>

<optional body — what and why, not how>
```

### Types

| Type | When to use |
|---|---|
| `feat` | New user-visible capability |
| `fix` | Corrects a bug |
| `docs` | Documentation only |
| `test` | Tests added or corrected, no source changes |
| `refactor` | Internal restructuring, behaviour unchanged |
| `perf` | Performance improvement |
| `build` | Build system (Makefile, vite.config, setup.ps1) |
| `ci` | Workflow files under `.github/workflows/` |
| `chore` | Dependency bumps, gitignore, tooling, generated files |
| `style` | Formatting only (no logic change) |
| `revert` | Reverts a previous commit |

### Scopes (useful for this project)

`api`, `frontend`, `model`, `pipeline`, `agent`, `data`, `ci`, `docs`, `repo`

### Examples

```
feat(api): add /predict/batch endpoint with CSV and JSON support
fix(api): redact filesystem paths from /model artifact metadata
docs(readme): rebuild project README as engineering showcase
ci(api): add contract tests for the four endpoints
chore(gitignore): close .env gaps
refactor(agent): extract dialogue FSM from chatbot loop
test(pipeline): add preprocessing leakage regression test
feat(web): implement the patient assessment shell
```

### What not to write

These message patterns signal that a commit needs a better description:

- `update`, `changes`, `fixes`, `stuff`, `work`, `final`, `test again`
- `re-trigger actions workflow` — use `workflow_dispatch` in the GitHub UI instead
- Hardcoded metric values in commit messages — the right place is a test or a JSON file

### One logical change per commit

A commit that fixes a bug, adds a test, updates the README, and bumps a dependency is four commits. Atomic commits make `git bisect` and `git revert` useful.

---

## Pull requests

Every change to `main` should go through a PR.

### Title

Follow the same `type(scope): description` format as commits. The PR title becomes the merge commit message if you squash.

### Description

Use the template in `.github/pull_request_template.md`. Fill in every section. The Validation section is the most important — describe exactly what you ran and what it produced.

### Checklist before marking ready

- CI passes (`tests`; plus the replacement frontend's own workflow if one exists)
- No secrets in any committed file
- Commit messages follow Conventional Commits
- Documentation updated if any user-visible behaviour changed
- No hardcoded metric numbers (all figures must come from `saved_models/tabular_metrics.json` or be measured at PR time with a method stated)
- A changed training or artifact path leaves `scripts/verify_bundle.py` passing on a clean checkout; never edit a manifest by hand to silence a mismatch
- A change to health, logging, metrics or batch limits keeps `tests/test_api_observability.py` green; access logs must never contain request payloads
- A change to the prediction path keeps `tests/test_privacy.py` green; if it starts writing a file, fix the code rather than the watcher
- The notice may not claim a property the code lacks: update `PRIVACY_NOTICE.md` and `src/services/privacy.py` together, or the cross-check fails
- A new privileged route takes `Depends(require_role(...))`; no route may read `Authorization` itself, and no log may contain a token or payload
- A rendered clinical artifact keeps abstentions as abstentions; `tests/test_review_packet.py` pins the packet, and clinical wording changes need sign-off recorded in the ADR

### Draft PRs

Open as a draft when the branch is in progress. Convert to ready when CI passes and the checklist is complete.

### Merging

Prefer a regular merge commit (not squash) to preserve the individual commits on the branch. Only squash if the branch has noisy "wip" commits that add no information.

---

## CI

CI runs on two platforms from the same source:

- **GitHub Actions:** `.github/workflows/tests.yml`
- **GitLab CI:** `.gitlab-ci.yml`

### `tests` (backend)

- Triggered: every push to any branch; every PR/MR; manual dispatch
- Python: 3.11 (pinned — matches the environment the metrics were measured in)
- Installs: `requirements.txt` + `requirements-advanced.txt` with PyTorch CPU wheels
- Command: `pytest -v`
- Data: `data/raw/uci_ckd.csv` is committed and available in CI

### GitLab mirror

GitHub is the source of truth. `.github/workflows/mirror-gitlab.yml` mirrors every branch and tag to
<https://gitlab.com/bereketadamsseged/ckd-detection> using the `GITLAB_TOKEN` repository secret. The
token is a project access token with `api` + `write_repository`, scoped to the `ckd-detection`
project, and expires 2027-03-02; rotate it before then. Do not push directly to GitLab — the next
mirror run will overwrite it.

The legacy frontend workflow (`frontend.yml`) was deleted with the frontend on 2026-11-28. There is
no Node build or TypeScript gate in CI today. A replacement frontend must add its own workflow; it
must not be folded into `tests.yml`, for the same reason the two were separate before: different
runtimes, caches, and failure meanings.

### Re-triggering CI

Use the "Run workflow" button (workflow_dispatch) in the GitHub Actions UI. Never commit an empty or content-free change just to trigger CI — those commits stay in the history and signal to reviewers that CI was broken.

### What CI does not cover yet

- E2E tests (Playwright) — appropriate once a replacement frontend is deployed
- Auth, rate-limit, and request-size tests — those features do not exist yet (TD-02)
- Coverage reporting — the 399-test suite gives adequate signal without a coverage gate
- Dependabot — manual quarterly dependency review preferred at this project scale

---

## Secrets and environment variables

**No secret may ever appear in a committed file.**

This is not a "try to remember" rule. The gitignore enforces it:

- Root `.env`, `.env.local`, and `.env.*.local` are ignored
- The GitLab mirror token is stored in GitHub Actions secrets as `GITLAB_TOKEN`; it is never committed and must be rotated before 2027-03-02
- No frontend currently ships, so there are no `VITE_*` variables to manage
- A replacement frontend must not receive secrets: every browser-visible value is public by
  construction, and the backend must stay the only holder of credentials

If a backend deployment requires credentials (database URLs, service keys), they go into environment variables on the hosting platform, never in `.env` files committed to the repository.

---

## Documentation

### Authoritative documents

| Document | Authority |
|---|---|
| `README.md` | Project overview and quick start |
| `AUDIT.md` | Engineering audit findings and fixes |
| `MODEL_CARD.md` | Model performance, limitations, intended use |
| `PROJECT_AUDIT.md` | Current audit, scorecard, findings, risks |
| `CURRENT_ARCHITECTURE.md` | Current-state architecture |
| `PROPOSED_ARCHITECTURE.md` | Proposed replacement architecture |
| `FEATURE_RECOMMENDATIONS.md` | Prioritised feature set |
| `TECHNICAL_DEBT.md` | Debt register |
| `DEVELOPMENT_ROADMAP.md` | Phased delivery plan |
| `RESEARCH_AND_METHODOLOGY_REVIEW.md` | Methods and validity review |
| `FRONTEND_REMOVAL_REPORT.md` | Removal scope, evidence, rollback |
| `docs/adr/0001-evidence-policy.md` | Decision record: minimum-evidence policy and abstention |
| `data/README.md` | Data sourcing, licensing, how to add a dataset |
| `REPOSITORY_GOVERNANCE.md` | This file — development conventions |

### Rules for documentation

- If a number appears in a document, its source must be stated. Hardcoded metrics become lies when the pipeline changes. Use `scripts/make_model_card.py --check` to detect staleness.
- Do not duplicate information across documents. One document owns a fact; others reference it.
- When behaviour changes, update the documentation in the same PR.
- Historical documents (`AUDIT.md`, `docs/archive/`) are retained as-is. They are not updated to reflect current state — that is what the current-state documents are for.
- Superseded documents belong under `docs/archive/<topic>/` with a `README.md` stating what replaced them. Do not leave them where a reader could mistake them for current, and do not file them in hidden or tool-specific directories.

---

## Dependencies

### Python

- Direct dependencies are pinned with `==` in `requirements.txt` and `requirements-advanced.txt`
- Only direct dependencies are pinned, not the full transitive closure — a full lockfile would require `pip-compile` or `poetry`, which adds tooling complexity for marginal gain at this project scale
- When updating a dependency: test locally, update the pinned version, commit as `chore(deps): bump <package> <old> → <new>`

### Node / frontend

No Node project is present. The legacy frontend and its lockfile were removed on 2026-11-28. A
replacement frontend must reintroduce a committed lockfile, a pinned Node version, and `npm ci` in
its own CI workflow.

---

## What is in main

`main` represents the project's current stable state. It should contain:

- All implemented Python source (`src/`, `api/`, `scripts/`, `config.py`)
- All tests (`tests/`)
- The public UCI CKD dataset (`data/raw/uci_ckd.csv`) — committed intentionally, CC BY 4.0
- All documentation listed in the Authoritative documents table
- Historical frontend specifications under `docs/archive/frontend-v1/`
- CI workflows (`.github/workflows/`)
- Sprint tags `sprint-0` through `sprint-6` on their original commits

---

## What never goes in main

- Real patient data — the gitignore blocks `data/raw/*` except the whitelisted UCI file
- Trained model binaries — `saved_models/` is gitignored and regenerable
- API keys, tokens, passwords, credentials of any kind
- `node_modules/` or Python virtual environments
- Generated reports when they can be regenerated by a script
- Content-free commits whose only purpose is to trigger CI
- Raw AI conversation transcripts or planning scratchpads

---

## Research integrity rules

These rules exist because this project reports measured numbers that could influence clinical decisions. Getting them wrong matters more than in most software projects.

1. **Never hardcode a metric.** Every accuracy, recall, specificity, AUC, or confidence interval in any document must be read from `saved_models/tabular_metrics.json` or measured at the time of writing with the method stated. `scripts/make_model_card.py --check` enforces this for `MODEL_CARD.md`.

2. **Label every result accurately.** Use the exact labels from the results table:
   - ✅ **VERIFIED** — measured by a clean run after all known bugs were fixed
   - ⚠️ **PROVISIONAL** — measured before a pipeline fix; will change when re-run
   - **SIMULATION** — the method is simulated (e.g. federated learning, synthetic pairing)
   - **PLANNED** — not yet implemented
   - **NOT VERIFIED** — claimed but not independently confirmed

3. **Comparisons must be model-for-model.** Comparing federated logistic regression against a centralized random forest measures the estimator change, not the federation cost. The correct comparison is the same model family trained both ways. AUDIT.md P1-9 documents the specific error that was made and fixed.

4. **Negative results are not hidden.** The multimodal fusion result (88.75%, below the 97.50% tabular baseline) is reported and its cause is diagnosed and documented. A future retrain that underperforms the current model does not overwrite the saved model (see `config.MIN_ACCEPTABLE_RECALL`).

5. **Confidence intervals are not decoration.** On 80 test rows, one misclassified patient moves accuracy by 1.25 points. A bare point estimate implies precision the sample cannot support. Every reported metric includes its Wilson 95% CI.

6. **A bundle is identified, not remembered.** Metrics and model card figures describe a specific set of artifact hashes, a data file and a source commit recorded in `saved_models/manifest.json`. Verify before quoting or promoting; a mismatch is information, not a file to overwrite. See `docs/ARTIFACT_PROMOTION.md`.

7. **The calibration scope is always stated.** `p_ckd` comes from a post-hoc calibrator fitted on UCI training data, so it is a probability for that population — not for an Ethiopian or any other unvalidated population. The response carries `score_kind` (`calibrated` / `uncalibrated`), so an older bundle cannot imply a guarantee it does not have. The agent and model card state this every time the score is displayed.

---

*Governance document established 2026-09-04. Update this document via a `docs(repo)` PR when conventions change.*
