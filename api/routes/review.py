from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from api.dependencies import require_prediction_service
from api.schemas import PatientAssessment
from api.security import require_role
from src.services.clinical_prediction import ClinicalPredictionService
from src.services.metrics import METRICS
from src.services.review_packet import render_packet


router = APIRouter(tags=["clinician"])


@router.post(
    "/review/packet",
    response_class=HTMLResponse,
    dependencies=[Depends(require_role("clinician"))],
)
def review_packet(
    patient: PatientAssessment,
    request: Request,
    service: ClinicalPredictionService = Depends(require_prediction_service),
):
    """A one-page review packet for a clinician, not for a patient.

    The auth dependency is declared first, so an unauthenticated caller gets
    401 before the body is even validated. The response is marked no-store:
    a browser must not keep a page that contains a patient summary.
    """
    result = service.predict_one(patient.model_dump(), explain=True)
    if result["status"] != "ok":
        METRICS.record_abstention(result["status"])

    html = render_packet(
        result,
        patient.model_dump(),
        request_id=request.state.request_id,
        generated_at=datetime.now(timezone.utc),
    )
    return HTMLResponse(
        html,
        headers={
            "Cache-Control": "no-store",
            "Pragma": "no-cache",
            "X-Robots-Tag": "noindex",
            "Content-Disposition": (
                f'inline; filename="ckd-review-{request.state.request_id}.html"'
            ),
        },
    )
