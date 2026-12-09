"""Bearer-token roles for the clinician-facing API.

This is a foundation, not an identity system. It answers three questions --
is the caller authenticated, which role do they hold, and what did they do --
using opaque tokens supplied by the deployment. It does **not** provide user
accounts, sessions, token expiry or OIDC; TD-02 stays open for a real
deployment (see docs/adr/0007-auth-roles-audit.md).

Two properties are deliberate:

* Tokens live only in configuration (``CKD_API_TOKENS``), never in code or the
  repository, and are compared with :func:`hmac.compare_digest` against every
  configured token before deciding, so a wrong token is not rejected by an
  early-exit lookup.
* Audit and errors identify a token by a short SHA-256 prefix, never the token.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from dataclasses import dataclass

#: Ordered by privilege. A route that needs ``clinician`` also admits ``admin``.
ROLE_LEVELS = {"viewer": 1, "clinician": 2, "admin": 3}

#: A short token is a guessable token. Enforced at configuration load so a
#: deployment fails loudly instead of running with a weak secret.
MIN_TOKEN_LENGTH = 32

ENV_VAR = "CKD_API_TOKENS"


class AuthConfigError(RuntimeError):
    """``CKD_API_TOKENS`` is present but not usable."""


@dataclass(frozen=True)
class Principal:
    role: str
    token_id: str

    def at_least(self, minimum: str) -> bool:
        return ROLE_LEVELS[self.role] >= ROLE_LEVELS[minimum]


def token_id(token: str) -> str:
    """A stable, non-reversible label for logs and audit.

    Twelve hex characters are enough to tell two tokens apart in an incident
    and far too few to recover the token.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()[:12]


def load_tokens(raw: str | None = None) -> dict[str, str]:
    """Parse ``CKD_API_TOKENS`` as ``{"<token>": "<role>"}``.

    An empty or absent value means authentication is not configured; the
    caller decides whether that is allowed (``/auth/whoami`` refuses to run).
    """
    if raw is None:
        raw = os.environ.get(ENV_VAR, "")
    if not raw.strip():
        return {}

    try:
        mapping = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise AuthConfigError(
            f"{ENV_VAR} must be a JSON object of token -> role; it is not valid JSON"
        ) from exc

    if not isinstance(mapping, dict):
        raise AuthConfigError(f"{ENV_VAR} must be a JSON object of token -> role")

    tokens: dict[str, str] = {}
    for token, role in mapping.items():
        if not isinstance(token, str) or not isinstance(role, str):
            raise AuthConfigError(f"{ENV_VAR} keys and values must be strings")
        if len(token) < MIN_TOKEN_LENGTH:
            raise AuthConfigError(
                f"a configured token is shorter than {MIN_TOKEN_LENGTH} characters"
            )
        if role not in ROLE_LEVELS:
            raise AuthConfigError(
                f"unknown role {role!r}; expected one of {sorted(ROLE_LEVELS)}"
            )
        tokens[token] = role
    return tokens


def parse_bearer(header: str | None) -> str | None:
    """The token from an ``Authorization: Bearer <token>`` header, if well formed."""
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer":
        return None
    value = value.strip()
    return value or None


def authenticate(
    header: str | None, tokens: dict[str, str] | None = None
) -> Principal | None:
    """Resolve a header to a principal, or ``None``.

    ``None`` deliberately covers both "no header" and "wrong token"; the route
    dependency turns either into the same 401 so a caller cannot probe which
    tokens exist.
    """
    token = parse_bearer(header)
    if token is None:
        return None
    tokens = load_tokens() if tokens is None else tokens
    if not tokens:
        return None

    matched: str | None = None
    for candidate, role in tokens.items():
        if hmac.compare_digest(candidate, token):
            matched = role
    if matched is None:
        return None
    return Principal(role=matched, token_id=token_id(token))
