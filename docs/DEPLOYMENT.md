# Deployment runbook (single-process prototype)

This is the operational guide for the clinical API image. It is **not** a
production procedure: the service has no authentication and no TLS, and it must
stay on loopback or behind a trusted boundary until TD-02 is resolved.

## Build and run

```bash
git clone https://github.com/Bereket18/ckd-detection.git
cd ckd-detection

SOURCE_COMMIT=$(git rev-parse HEAD) SOURCE_BRANCH=$(git branch --show-current) \
  docker compose up --build
```

The build installs the API requirements, trains the bundle, verifies every
manifest hash and smoke-tests an explained prediction. A build failure means the
image is not servable; do not bypass it.

Without compose:

```bash
docker build -t ethiockd-api:local --build-arg SOURCE_COMMIT=$(git rev-parse HEAD) .
docker run --rm -p 127.0.0.1:8000:8000 --read-only --tmpfs /tmp:size=256m \
  --security-opt no-new-privileges:true --cap-drop ALL ethiockd-api:local
```

## Checks

```bash
curl -fsS http://127.0.0.1:8000/health/live       # process
curl -fsS http://127.0.0.1:8000/health/ready      # inference + SHAP
curl -fsS http://127.0.0.1:8000/metrics | head
curl -fsS http://127.0.0.1:8000/privacy          # notice version + gaps
```

- `/health/live` answers as long as the process can accept requests.
- `/health/ready` returns 503 when the bundle is missing, the schema does not
  match, inference fails, SHAP returns nothing, or the probe exceeds
  `CKD_READINESS_TIMEOUT_SECONDS` (default 5).
- `/health` is the verbose human status, not the orchestrator probe.
- `/privacy` returns the notice facts; the readable notice is
  [PRIVACY_NOTICE.md](../PRIVACY_NOTICE.md) and retention is
  [docs/DATA_RETENTION.md](DATA_RETENTION.md).

The compose health check uses `/health/ready`, so a container that cannot serve
is reported unhealthy rather than merely "running".

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `CKD_MAX_BATCH_BYTES` | `5000000` | Maximum batch body size in bytes; larger requests get 413 |
| `CKD_MAX_BATCH_ROWS` | `5000` | Maximum rows in a batch; larger requests get 413 |
| `CKD_CORS_ALLOW_ORIGINS` | empty | Comma-separated allowed origins; empty means no CORS grant |
| `CKD_READINESS_TIMEOUT_SECONDS` | `5` | Readiness probe timeout |

These are application backstops. A reverse proxy should enforce tighter limits
and request timeouts.

## Logs

One JSON line per request on stdout:

```json
{"event":"http_request","request_id":"...","method":"POST","route":"/predict","status":200,"duration_ms":12.3}
```

- The route template (`/predict`), never the raw URL, is logged.
- Query strings, headers and bodies are not logged.
- `X-Request-ID` is returned on every response and can be quoted in an incident
  note without including clinical data.

Uvicorn's duplicate access log is disabled (`--no-access-log`); the middleware
is the only access-log writer.

Logs are the one place usage data persists. The application does not rotate or
expire them; that is the operator's job. See
[docs/DATA_RETENTION.md](DATA_RETENTION.md) for the recommended retention and
for what must not be configured at the proxy.

## Metrics

`GET /metrics` exposes Prometheus text:

- `ethiockd_http_requests_total{method,route,status}`
- `ethiockd_http_errors_total{method,route,status}` for 5xx
- `ethiockd_abstentions_total{status}`
- `ethiockd_http_request_duration_seconds_{bucket,sum,count}{method,route}`
- `ethiockd_model_info{version,score_kind}` after the first readiness probe

The metrics endpoint is unauthenticated like the rest of the prototype. Scrape
it from inside the deployment boundary.

## Stop, update, roll back

```bash
docker compose down
git fetch && git checkout <verified-commit>
SOURCE_COMMIT=$(git rev-parse HEAD) docker compose up --build -d
```

Keep the previous image tag and its build commit. To roll back, start the
previous image; verify `/health/ready` and record the new `ethiockd_model_info`
version. The bundle manifest inside the running image can be inspected with:

```bash
docker run --rm --entrypoint python ethiockd-api:local -c \
  "import json;print(json.load(open('saved_models/manifest.json'))['code'])"
```

## What this runbook does not cover

- TLS termination (put a reverse proxy in front; the compose file exposes only
  loopback).
- Authentication, authorisation or audit (TD-02).
- Privacy notice, consent or retention (TD-24). The notice and
  `docs/DATA_RETENTION.md` exist and `GET /privacy` serves them; consent records,
  deletion and audit do not.
- Multi-replica coordination or a durable database.
- Backup/restore: the bundle is reproducible from the pinned code and committed
  UCI data; there is no patient data store to back up.

Do not describe a deployment as clinically usable on the strength of this
runbook. Clinical sign-off and external validation are separate blockers.
