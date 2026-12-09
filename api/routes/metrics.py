from fastapi import APIRouter
from fastapi.responses import PlainTextResponse

from src.services.metrics import CONTENT_TYPE_LATEST, METRICS


router = APIRouter(tags=["system"])


@router.get("/metrics", include_in_schema=False)
def metrics():
    """Prometheus exposition.

    Deliberately unauthenticated like the rest of this prototype; scrape it
    only from inside the deployment boundary until TD-02 is resolved.
    """
    return PlainTextResponse(METRICS.render(), media_type=CONTENT_TYPE_LATEST)
