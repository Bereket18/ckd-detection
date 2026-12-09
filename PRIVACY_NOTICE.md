# Privacy notice — EthioCKD-Agent clinical API (research prototype)

**Version 1.0 · Effective 2026-12-09 · Status: draft for ethics and legal review**

This notice describes what the software does today, not what a hospital policy
might require later. Where something is missing, it says so. It must be reviewed
by the pilot's ethics and legal owners before any real patient data is entered;
until then the API is for synthetic, public and de-identified test data only.

## What this software is

A research screening prototype for chronic kidney disease. It returns a risk
band and the model's reasons for one patient assessment. It is **not a medical
device and not a diagnosis**, and no output should be given to a patient as one.
Clinical sign-off, local validation and a supervised pilot are still outstanding.

## What data it processes

A request may contain up to 24 clinical fields: age, blood pressure, specific
gravity, albumin, sugar, blood glucose, blood urea, serum creatinine, sodium,
potassium, haemoglobin, packed cell volume, white cell count, red cell count and
the urine/blood morphology flags. Every field is optional in the schema, but the
evidence policy abstains when the core panel is missing.

There are no names, identifiers, addresses, dates of birth, free text or images
in the API contract. Nothing prevents a caller from putting an identifier in a
field the schema does not expect — unknown fields are rejected with 422 — but the
service does not need one and does not ask for one.

## What happens to a request

- The request is scored in the API process's memory and the response is returned.
- The application does **not** write the request to disk, a database, a queue,
  a cache or a temporary file. It does not keep it after the response is sent.
- No cookies, sessions or user accounts exist, so there is nothing to link two
  requests to the same person.
- Restarting the process loses nothing, because nothing was stored.

## What is logged and measured

Each request produces one JSON log line with the request ID, method, **route
template** (for example `/predict`), status code and duration. The query string,
headers and body are not logged, so clinical values do not appear in logs.

`GET /metrics` exposes counters for requests, 5xx errors, abstentions and latency,
including the loaded model version. Metric labels are bounded (method, route
template, status); a URL or a patient value is never a label.

Logs and metrics are retained by whoever operates the deployment, not by the
application. See [docs/DATA_RETENTION.md](docs/DATA_RETENTION.md).

## What leaves the machine

Nothing, by default. The API calls no external service, downloads nothing at
request time and sends no telemetry.

The experimental federated path is different: a participating hospital would send
**model parameters and aggregate counts**, never rows or patient-level records.
That path is a prototype with no authentication, no TLS, no differential privacy
and no secure aggregation, and it is not part of this API image.

## Who can access data

The API has **no authentication or authorisation** yet. It must stay on loopback
or behind a trusted network boundary, and only people authorised for the pilot
may operate it. There is no audit trail of who scored what: authentication
decisions are recorded by token label and role, but a score is not tied to a
person.

## Not implemented yet

- Consent capture and a consent record.
- Authentication, roles and per-user audit.
- A deletion or access-request workflow — there is no stored patient record to
  delete today, but a pilot with follow-up data would need one.
- TLS inside the image; a reverse proxy must terminate it.
- Retention and deletion jobs for operator-collected logs.

These are tracked in [TECHNICAL_DEBT.md](TECHNICAL_DEBT.md) (TD-02, TD-24) and
must be closed before a supervised pilot handles real patient data.

## Contact

Open an issue at <https://github.com/Bereket18/ckd-detection/issues> for privacy
questions about this prototype. A named data-protection contact is part of pilot
governance and has not been designated yet.
