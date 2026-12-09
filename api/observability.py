"""Request IDs, structured access logs, and request metrics.

Every response carries ``X-Request-ID`` so a clinician report or an incident can
be tied to one request. The access log records the method, the **route
template**, the status, the duration and that ID. It does not record the query
string, headers, or body: those can carry patient values, and a log is not a
place to discover that after the fact.

The middleware is deliberately the only place that writes access logs, so a
route cannot accidentally log a payload later.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware

from src.services.metrics import METRICS

REQUEST_ID_HEADER = "x-request-id"
_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")

logger = logging.getLogger("ethiockd.access")


def configure_logging() -> None:
    """Attach one stdout handler if nothing else configured this logger.

    Uvicorn configures its own loggers, not ours, so without this an INFO
    access line would be dropped by Python's last-resort handler. Kept
    idempotent because the app module can be imported more than once in tests.
    """
    if logger.handlers:
        return
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def request_id_for(incoming: str | None) -> str:
    """Reuse a caller's correlation ID only when it is safe to log.

    An arbitrary header value could contain newlines or quotes and forge log
    entries, so anything outside a small character set is replaced rather than
    echoed.
    """
    if incoming and _VALID_REQUEST_ID.fullmatch(incoming):
        return incoming
    return uuid.uuid4().hex


def _route_template(request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) and path else "unmatched"


class ObservabilityMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request_id = request_id_for(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        route = "unmatched"
        started = time.perf_counter()

        try:
            response = await call_next(request)
        except Exception:
            route = _route_template(request)
            duration = time.perf_counter() - started
            METRICS.record_request(request.method, route, 500, duration)
            _log_request(request_id, request.method, route, 500, duration)
            raise

        route = _route_template(request)
        duration = time.perf_counter() - started
        response.headers[REQUEST_ID_HEADER] = request_id
        METRICS.record_request(request.method, route, response.status_code, duration)
        _log_request(request_id, request.method, route, response.status_code, duration)
        return response


def _log_request(
    request_id: str, method: str, route: str, status: int, duration: float
) -> None:
    logger.info(
        json.dumps(
            {
                "event": "http_request",
                "request_id": request_id,
                "method": method,
                "route": route,
                "status": status,
                "duration_ms": round(duration * 1000, 2),
            },
            separators=(",", ":"),
        )
    )
