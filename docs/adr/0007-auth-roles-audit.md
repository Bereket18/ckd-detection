# ADR 0007 — Bearer-token roles and an audit trail

- **Status:** Accepted
- **Date:** 2026-12-09
- **Deciders:** Engineering
- **Related:** `src/services/auth.py`, `src/services/audit.py`,
  `api/security.py`, `TECHNICAL_DEBT.md` TD-02

## Context

TD-02 records that anyone who can reach the port can score, read model metadata
and (next) use clinician routes, with no roles and no audit trail. The next
workstream adds a clinician review packet and an exception queue, and those
routes must not exist unprotected. A full OIDC integration is a deployment
project with an identity provider the pilot does not have yet; shipping the
clinician routes first and "adding auth later" would repeat the pattern this
repository is trying to stop.

## Decision

Add a small authentication and authorisation layer now, and keep its limits
explicit.

### Tokens and roles

- `CKD_API_TOKENS` is a JSON object mapping an opaque token to one of
  `viewer`, `clinician`, `admin`. No token is stored in the repository.
- Tokens must be at least 32 characters; a shorter one, an unknown role,
  malformed JSON or a non-object value is a startup-time `AuthConfigError`
  inside the route, not a silent downgrade.
- Comparison uses `hmac.compare_digest` against every configured token. A wrong
  token and a missing one produce the same 401, so a caller cannot probe which
  token exists.
- Roles are hierarchical: `admin` satisfies `clinician`, which satisfies
  `viewer`.
- `require_role(minimum)` is the single dependency a route uses. With no tokens
  configured it returns **503**, not anonymous access: forgetting configuration
  must not open a clinician route.

### Audit

- Every decision writes one JSON line to the `ethiockd.audit` logger:
  event, UTC timestamp, request ID, token label (`sha256(token)[:12]`), role,
  route template and outcome.
- The token, the `Authorization` header and the request body are never logged.
  The access log already excludes headers and bodies; this keeps the audit log
  from reintroducing them.
- Denied and forbidden attempts are recorded, not only successful ones.

### Surface

- `GET /auth/whoami` requires any authenticated role and returns the role and
  token label. It exists so a deployment can verify a token without a
  clinician route, and so the role check is exercised in the image.

## Consequences

- The clinician routes can be built against a tested gate instead of an
  unauthenticated port.
- Prediction routes remain unauthenticated by design until the deployment
  decides whether they are clinician-only or kiosk-facing. Auth is not silently
  applied to them, and the docs say so.
- There is still no OIDC, no session, no token expiry, no rotation API and no
  per-user identity. A token is a shared secret, not a person; two clinicians
  using one token are indistinguishable. OIDC and per-user audit remain TD-02.
- Environment variables are visible to `docker inspect` and to a privileged
  process. A deployment should pass the value through a secret mechanism and
  treat it as a credential; this prototype documents the risk rather than
  solving it.
- The audit log is stdout. Retention and routing are the operator's
  responsibility, as with access logs (`docs/DATA_RETENTION.md`).

## Alternatives considered

- **OIDC now.** The right end state, but it needs an identity provider, redirect
  handling and session policy. Deferred until a pilot host exists; recorded in
  TD-02.
- **HTTP Basic with a users file.** Encourages passwords and a user store before
  there is an identity system, without giving roles or audit.
- **Leave prediction and clinician routes open until OIDC.** Rejected: the
  clinician packet will contain a patient summary, and an unprotected route that
  returns it is worse than a token-only prototype.
- **Return 401 instead of 503 when unconfigured.** Rejected: it looks like a
  caller error and hides a deployment mistake. 503 plus an audit line names the
  real problem.
