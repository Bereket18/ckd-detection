"""The privacy statement the service can serve about itself.

The notice lives in ``PRIVACY_NOTICE.md`` because it is a document people read.
This module carries the machine-readable facts that ``GET /privacy`` returns and
that tests pin: the version, the effective date, the no-persistence claim, and
the gaps. Keeping one copy of the facts means the endpoint cannot quietly claim
a property the document does not state; ``tests/test_privacy.py`` cross-checks
the version and date against the Markdown file.
"""

from __future__ import annotations

NOTICE_VERSION = "1.0"
EFFECTIVE_DATE = "2026-12-09"
NOTICE_DOCUMENT = "PRIVACY_NOTICE.md"
RETENTION_DOCUMENT = "docs/DATA_RETENTION.md"

#: The application stores no request payload. This is asserted by tests that
#: watch file opens during a prediction, not by this flag.
NO_PERSISTENCE = True

SUMMARY = (
    "Requests are scored in memory and are not written to disk, a database or a queue.",
    "Each access-log line carries a request ID, method, route template, status and duration.",
    "Query strings, headers and request bodies are never logged.",
    "/metrics exposes bounded counters and latency; no URL or patient value is a label.",
    "The API calls no external service and sends no telemetry.",
)

#: Stated plainly so a reader of /privacy is not left to infer them from a gap.
NOT_IMPLEMENTED = (
    "Consent capture and a consent record.",
    "Authentication, roles and per-user audit.",
    "A deletion or access-request workflow (there is no stored record today).",
    "TLS termination inside the image; a reverse proxy must provide it.",
    "Retention and deletion jobs for operator-collected logs.",
)

STATUS = "draft for ethics and legal review"


def notice() -> dict:
    """The payload for ``GET /privacy``."""
    return {
        "version": NOTICE_VERSION,
        "effective_date": EFFECTIVE_DATE,
        "status": STATUS,
        "no_persistence": NO_PERSISTENCE,
        "summary": list(SUMMARY),
        "not_implemented": list(NOT_IMPLEMENTED),
        "documents": [NOTICE_DOCUMENT, RETENTION_DOCUMENT],
        "contact": "https://github.com/Bereket18/ckd-detection/issues",
        "disclaimer": (
            "Research screening prototype. Not a medical device or a diagnosis. "
            "Do not enter real patient data until ethics and legal review are complete."
        ),
    }
