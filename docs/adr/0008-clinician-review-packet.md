# ADR 0008 — Clinician review packet

- **Status:** Accepted
- **Date:** 2026-12-10
- **Deciders:** Engineering; clinical wording pending sign-off
- **Related:** `src/services/review_packet.py`, `api/routes/review.py`,
  ADR 0001 (evidence policy), ADR 0007 (auth), `FEATURE_RECOMMENDATIONS.md` 2.3

## Context

The API returns JSON for software. A clinician in a supervised pilot needs a
page they can read during a consultation and print into the pilot's paper
record, and the evidence policy's abstentions must survive that rendering: an
abstained row must not become a packet that shows a band.

## Decision

Add `POST /review/packet`, clinician-gated, returning one standalone HTML page.

### Content rules

- The packet names what it is: a research prototype, not a diagnosis or a
  medical device, for supervised-pilot use only.
- An abstention renders as an abstention: no band, no score, no follow-up
  category, with the policy's reason shown.
- A scored row shows the band, the model score labelled "not a diagnosis;
  thresholds provisional", the evidence summary (provided vs imputed per field,
  including the imputation marker), the top SHAP factors with direction, and a
  low-evidence note that the band was capped at MODERATE.
- The follow-up categories are review paths (priority review / clinician review
  / routine review), derived from provisional thresholds and labelled as such.
  No treatment, dosage or referral rule appears in the packet.
- Limitations state the UCI-only training, the provisional thresholds and the
  no-storage property. A reviewer name/date line exists because the packet is
  meant to be printed; the decision itself is recorded outside this packet.

### Implementation rules

- Server-rendered HTML with `html.escape` on every dynamic value, including
  feature names and explanation text that come from model output. No template
  engine, no client-side JavaScript, no external assets or fonts, so the page
  works offline and cannot load anything.
- `Cache-Control: no-store`, `Pragma: no-cache` and `X-Robots-Tag: noindex` on
  every packet response; a browser must not retain a patient summary. The
  `Content-Disposition` filename carries the request ID.
- The route requires `clinician` or above (ADR 0007). The auth dependency is
  declared before body validation, so an unauthenticated caller gets 401 rather
  than a 422 that echoes the rejected body.
- The route writes nothing; generation is a pure function of the prediction
  result and the request row, and a test watches the file APIs to keep it that
  way.

## Consequences

- A pilot has something a clinician can actually hold, with abstentions intact.
- The packet is HTML only. PDF is produced by the browser's print dialog; a
  server-side PDF renderer would add a heavy, historically vulnerable
  dependency for a step a browser already does.
- The displayed score is a calibrated model score, not a validated clinical
  probability. Clinical sign-off on the display (thresholds, wording, whether
  to show the number at all) is still outstanding and is recorded in the
  limitations the packet itself prints.
- The packet contains a patient summary, which is why it is the first route
  that refuses to run without configured tokens.
- Follow-up categories are engineering wording, not clinical guidance; they must
  be reviewed with the same sign-off as the bands before any real use.

## Alternatives considered

- **Have the caller render it from `/predict` JSON.** Rejected: it recreates the
  page in every client, and the abstention and wording rules would live in
  client code this repository cannot test.
- **Server-side PDF (WeasyPrint).** Rejected for now: heavyweight dependency,
  native build, and the browser already prints.
- **A Jinja2 template.** Rejected for one page: the escape-by-construction
  renderer is smaller, and template auto-reload/path mistakes are a class of
  bug this avoids.
- **Show no probability at all pending sign-off.** Considered; the number is
  already returned by `/predict`, so hiding it in the packet would make the
  packet less informative than the API. Instead it is labelled unvalidated, and
  sign-off decides the final presentation.
