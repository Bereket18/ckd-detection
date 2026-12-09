from fastapi import APIRouter

from src.services.privacy import notice


router = APIRouter(tags=["system"])


@router.get("/privacy")
def privacy_notice():
    """The notice a caller can read before sending a clinical row.

    Served from the same module the tests read, so the endpoint cannot claim a
    version or a property that the document does not state.
    """
    return notice()
