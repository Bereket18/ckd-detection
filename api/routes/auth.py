from fastapi import APIRouter, Depends

from api.security import require_role
from src.services.auth import MIN_TOKEN_LENGTH, ROLE_LEVELS, Principal


router = APIRouter(tags=["system"])


@router.get("/auth/whoami")
def whoami(principal: Principal = Depends(require_role("viewer"))):
    """Name the caller's role without re-exposing the token.

    Useful for a deployment to check a token, and for the pilot to confirm a
    role before a clinician route exists.
    """
    return {
        "authenticated": True,
        "role": principal.role,
        "token_id": principal.token_id,
        "roles": sorted(ROLE_LEVELS, key=ROLE_LEVELS.get),
        "token_min_length": MIN_TOKEN_LENGTH,
    }
