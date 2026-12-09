"""Role enforcement for clinician routes.

``require_role`` is the only place a route asks "may this caller do this?".
It resolves the bearer token, records the decision in the audit log, and
returns the principal so the route can name the actor without re-parsing the
header.
"""

from __future__ import annotations

from fastapi import HTTPException, Request, status

from src.services import audit
from src.services.auth import (
    ROLE_LEVELS,
    AuthConfigError,
    Principal,
    authenticate,
    load_tokens,
)


def _action(request: Request) -> str:
    route = request.scope.get("route")
    path = getattr(route, "path", None)
    return path if isinstance(path, str) and path else request.url.path


def _request_id(request: Request) -> str | None:
    return getattr(request.state, "request_id", None)


def require_role(minimum: str = "viewer"):
    """A dependency admitting callers at or above ``minimum``.

    Roles are hierarchical: ``admin`` satisfies ``clinician``, and ``clinician``
    satisfies ``viewer``. With no ``CKD_API_TOKENS`` configured the endpoint
    refuses to run (503) rather than silently allowing anonymous access -- a
    clinician route must not be reachable just because a deployment forgot
    its configuration.
    """
    if minimum not in ROLE_LEVELS:
        raise ValueError(f"unknown minimum role {minimum!r}")

    def dependency(request: Request) -> Principal:
        action = _action(request)
        request_id = _request_id(request)
        try:
            tokens = load_tokens()
        except AuthConfigError as exc:
            audit.record(
                "auth.unconfigured",
                request_id=request_id,
                actor=None,
                role=None,
                action=action,
                outcome="unavailable",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=str(exc),
            ) from exc

        if not tokens:
            audit.record(
                "auth.unconfigured",
                request_id=request_id,
                actor=None,
                role=None,
                action=action,
                outcome="unavailable",
            )
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=(
                    "authentication is not configured; set CKD_API_TOKENS before "
                    "using this endpoint"
                ),
            )

        principal = authenticate(request.headers.get("authorization"), tokens)
        if principal is None:
            audit.record(
                "auth.denied",
                request_id=request_id,
                actor=None,
                role=None,
                action=action,
                outcome="denied",
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="missing or invalid bearer token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not principal.at_least(minimum):
            audit.record(
                "auth.forbidden",
                request_id=request_id,
                actor=principal.token_id,
                role=principal.role,
                action=action,
                outcome="forbidden",
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"role {principal.role!r} may not use this endpoint",
            )

        audit.record(
            "auth.allowed",
            request_id=request_id,
            actor=principal.token_id,
            role=principal.role,
            action=action,
            outcome="allowed",
        )
        request.state.principal = principal
        return principal

    return dependency
