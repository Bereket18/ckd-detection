# ADR 0006 — No-persistence privacy baseline

- **Status:** Accepted
- **Date:** 2026-12-09
- **Deciders:** Engineering; ethics/legal review pending
- **Related:** `PRIVACY_NOTICE.md`, `docs/DATA_RETENTION.md`, `api/routes/privacy.py`,
  `TECHNICAL_DEBT.md` TD-02, TD-24

## Context

TD-24 records that the system had no privacy notice, consent record, retention
policy, deletion path or audit log. The next workstream is a clinician-facing
supervised pilot, and even a pilot that only scores a request needs to state
what it does with the data.

Two failure modes matter more than a missing policy document:

1. A notice that claims a property the code does not have (for example "we do
   not store requests" while a route writes a cache).
2. A policy that reads as complete while consent, auth and audit are absent.

## Decision

Adopt **no persistence of clinical payloads** as the default and make the claim
checkable.

- The service keeps a request only in memory for the life of the request. No
  route writes a request to disk, a database, a queue or a temporary file.
- A test watches `builtins.open`, `io.open` and `os.open` during single, batch
  and abstaining predictions and fails on any write. A companion test proves
  the watcher catches a write, so the guarantee is not vacuous.
- Access logs stay payload-free: request ID, method, route template, status and
  duration. No query string, headers or body.
- `GET /privacy` serves the notice facts from `src/services/privacy.py`:
  version, effective date, the no-persistence claim, the summary and an explicit
  list of what is **not** implemented. A test cross-checks the version, date and
  gap topics against `PRIVACY_NOTICE.md`.
- `PRIVACY_NOTICE.md` is written in plain language and marked
  *draft for ethics and legal review*. `docs/DATA_RETENTION.md` lists every place
  data can exist, including operator-owned logs and the experimental federated
  path.
- The request model has no identifier field, and an unexpected field such as a
  name is rejected with 422.

## Consequences

- A deployment can answer "what happens to a row?" with a test, not an
  assertion.
- `/privacy` carries no consent machinery; it is a notice, not a consent record.
- A pilot that stores assessments or follow-up data leaves this baseline and
  needs consent, retention, deletion, access control, audit and a DPIA first.
- The write watcher is process-local. It proves the application writes nothing;
  it cannot constrain the reverse proxy or the log collector, which is why the
  retention document assigns those to the operator.
- Error responses can echo a rejected value back to the caller (Pydantic's 422
  detail includes the offending input). That is a response to the submitter, not
  a log or a third party, and the access log does not include it.

## Alternatives considered

- **Write a policy document only.** Rejected: the claim most likely to be wrong
  is the one about persistence, and prose cannot detect a regression.
- **Add a database now to support audit.** Rejected: it creates the record TD-24
  says does not exist yet, without consent, retention or access control.
- **Put the notice in the OpenAPI description.** Rejected: it is not where a
  clinician looks, and it cannot carry a versioned review status.
- **Log a hash of the request for de-duplication.** Rejected: a hash of a small
  clinical vector is close to the vector, and there is nothing to de-duplicate.
