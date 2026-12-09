"""One audit line per privileged decision.

An audit trail that repeats the clinical payload is a second copy of the
record. This log therefore carries only what an investigation needs to
reconstruct *who did what*: the event, request ID, token label, role, the route
template and the outcome. It never carries the header, the token, the body or a
field value.

Audit records go to their own logger so a deployment can route them to a
separate, longer-lived sink than access logs.
"""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

logger = logging.getLogger("ethiockd.audit")


def configure_logging() -> None:
    """Attach exactly one stdout handler, idempotently."""
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def record(
    event: str,
    *,
    request_id: str | None,
    actor: str | None,
    role: str | None,
    action: str,
    outcome: str,
) -> None:
    logger.info(
        json.dumps(
            {
                "event": event,
                "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "request_id": request_id,
                "actor": actor,
                "role": role,
                "action": action,
                "outcome": outcome,
            },
            separators=(",", ":"),
        )
    )
