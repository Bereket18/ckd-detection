# Data retention policy (research prototype)

**Applies to:** `ethiockd-api` (the FastAPI inference service) and its deployment
**Status:** draft for ethics and legal review · **Version:** 1.0 · **Date:** 2026-12-09

The governing rule is **no persistence of clinical payloads**. The application
scores a request in memory and returns the response; it does not keep the
request. This document lists every place data can exist so the claim can be
checked rather than assumed.

## What the application stores

| Data | Where it exists | Retention | Leaves the process? |
|---|---|---|---|
| Request payload (24 clinical fields) | Process memory for the life of the request | Not retained; no write path | No |
| Model inputs after imputation | Process memory | Not retained | No |
| SHAP values and explanation | Process memory, then the response body | Not retained | Only to the caller |
| Response body | The calling client | Caller's policy — outside this software | Yes, to the caller |
| Access log line | Operator's log sink (stdout by default) | Operator's policy; recommended ≤ 30 days | No payload, only route/status/timing |
| Auth audit line | Operator's log sink (stdout by default) | Operator's policy; recommended ≤ 30 days | Token label, role, route, outcome — no token or payload |
| Metrics counters | Process memory | Life of the process; reset on restart | Scraped by the operator's monitoring |
| Model bundle (`saved_models/`) | Image filesystem or local build | Life of the image/release | No patient data in it |
| Federated model updates (experimental) | Coordinator memory in the prototype | Not retained after the round | Parameters and counts only, no rows |

Nothing in the table is joined to a patient identifier, because the API has no
identifier field, no account and no session.

## What is deliberately absent

- No database, object store, queue or cache in the runtime path.
- No temporary file for a request. Matplotlib and numba caches are redirected to
  `/tmp` in the container and contain library data, not request content.
- No analytics, crash-reporting SDK or outbound telemetry.
- No backups of payloads, because no payload is stored to back up.

## Operator responsibilities

The application cannot enforce these; a deployment must.

1. **Log rotation.** Container stdout is collected by the platform. Configure
   rotation and a maximum age (30 days is a reasonable default for a pilot).
2. **Metrics scope.** `/metrics` is unauthenticated like the rest of the
   prototype. Scrape it only from inside the deployment boundary.
3. **Network boundary.** The image has no TLS and no authentication (TD-02).
   Keep it on loopback or behind a trusted proxy until auth is implemented.
4. **Access to logs.** Access logs contain request IDs, status codes and timing.
   They do not contain clinical values, but they can still reveal usage volume
   and availability; restrict who can read them.
5. **No payload logging at the proxy.** A reverse proxy or APM must not be
   configured to capture request bodies for this service.

## If follow-up is enabled later

A pilot that stores assessments, follow-up outcomes or clinician decisions
creates a patient record and needs, before the first real record:

- a consent record and its withdrawal path;
- a named retention period per data class, with a deletion job;
- access control and per-user audit;
- an export and erasure procedure;
- a data-protection impact assessment.

Until then, the correct deployment is stateless with synthetic or de-identified
data. See [PRIVACY_NOTICE.md](../PRIVACY_NOTICE.md) and TD-24 in
[TECHNICAL_DEBT.md](../TECHNICAL_DEBT.md).
