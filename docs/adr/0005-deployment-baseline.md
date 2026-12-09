# ADR 0005 — Containerised serving baseline

- **Status:** Accepted
- **Date:** 2026-12-09
- **Deciders:** Engineering
- **Related:** `docs/DEPLOYMENT.md`, `Dockerfile`, `compose.yaml`,
  `TECHNICAL_DEBT.md` TD-17, TD-23

## Context

The API ran from a developer shell with `uvicorn`. There was no image, no
readiness contract, no request correlation, no metrics and no bounded batch
input. An operator could not answer "is this process able to score a row right
now?" without opening a Python prompt, and a batch request could exhaust memory
before any application check ran.

The bundle is built from data and code, and `saved_models/` is gitignored. A
container therefore has to either mount a bundle or build one. Mounting makes
the image dependent on an external directory that might not match its code;
building inside the image makes the container self-contained and verifiable.

## Decision

Ship a CPU-only image and a local compose file, with the deployment contract
below.

### Image

- `python:3.11-slim`, non-root `app` user, no build toolchain left behind.
- Installs `requirements-api.txt` (core + SHAP), not the imaging/federated
  stack. Torch and Ray are not imported by the API.
- Runs `scripts/bootstrap_artifacts.py` during the build, so the image cannot
  be produced with an absent, tampered or schema-incompatible bundle.
- Takes `SOURCE_COMMIT`/`SOURCE_BRANCH` build args because the build context
  has no `.git`; `artifact_manifest.git_state()` falls back to those values so
  the manifest still names the code revision.
- Runs read-only in compose, with `no-new-privileges`, all capabilities
  dropped, and `/tmp` as tmpfs. Matplotlib and numba caches are redirected to
  `/tmp`, and bytecode writing is disabled.

### Health

- `/health/live` — process liveness only, no dependency call.
- `/health/ready` — loads the service, scores one core-complete probe row with
  SHAP, and returns 503 on failure or timeout. The probe is synthetic; it is
  not a patient record and it is not a clinical claim.
- `/health` remains the verbose artifact status for humans.

### Observability

- Every response carries `X-Request-ID`; a caller-supplied ID is reused only if
  it matches a small safe character set, otherwise it is replaced.
- One JSON access line per request: request ID, method, **route template**,
  status and duration. No query string, headers or body.
- `/metrics` exposes Prometheus text: request/error counters, abstentions,
  a latency histogram and a model-info gauge. Labels are bounded (method,
  route template, status); a URL or patient value is never a label.

### Limits and origins

- Batch requests are capped by bytes (default 5 MB) and rows (default 5,000),
  checked in the application before parsing (TD-17). A proxy may impose
  tighter limits.
- CORS has no allowed origins unless `CKD_CORS_ALLOW_ORIGINS` is set. The old
  hardcoded frontend ports are gone (TD-14).

## Consequences

- A clean checkout can build an image that is self-contained and verified.
- Readiness now distinguishes "loaded once" from "can serve now" (TD-23).
- Logs are useful for correlation without becoming a second copy of the
  clinical payload.
- The image is larger than a bare Python install because scikit-learn, XGBoost
  and SHAP are real dependencies of the served path. It is still far smaller
  than installing torch and Ray.
- Docker is not available on the development machine, so the image is built and
  exercised only in GitHub Actions. That is stated in the PR and the runbook;
  it is not a local claim.
- The container has **no TLS and no authentication**. It binds to loopback in
  compose and must stay behind a trusted boundary until TD-02 is resolved.
- There is still no privacy/consent implementation or durable audit log; that
  is the next workstream, not a property of this image.

## Alternatives considered

- **Mount `saved_models/` from the host.** Rejected: the image and bundle could
  drift independently, and a deployment would depend on a directory that is not
  part of the release.
- **Build the bundle in an init container.** Reasonable later, but it requires a
  shared volume and an orchestration layer this prototype does not have.
- **Use `python:3.11` instead of `-slim`.** Rejected: hundreds of megabytes of
  compilers that the runtime does not need.
- **Add `prometheus_client`.** Rejected for five metrics: an in-repo registry is
  smaller, testable and has no configuration surface.
- **Log request bodies for debugging.** Rejected: that is how patient data ends
  up in a log aggregator. Correlation IDs plus a route template are sufficient
  for operations.
- **Keep permissive CORS for a frontend that does not exist.** Rejected: the
  frontend was removed; the safe default is no cross-origin grant.
