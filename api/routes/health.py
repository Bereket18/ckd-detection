import asyncio

from fastapi import APIRouter
from fastapi.responses import JSONResponse

import config
from api.dependencies import get_prediction_service
from api.schemas import HealthResponse, PatientAssessment
from src.services.clinical_prediction import ArtifactLoadError, SchemaCompatibilityError
from src.services.metrics import METRICS


router = APIRouter(tags=["system"])

# A core-complete, otherwise-unknown row, so the probe exercises the model and
# SHAP without pretending to be a patient encounter. The service requires every
# feature key to be present (unknown is ``null``), so the row is built through
# the request model rather than as a partial dict: a probe that is not a valid
# request would fail readiness while the API was actually serving.
_CORE_PROBE = {
    "age": 55,
    "bp": 80,
    "sc": 1.2,
    "hemo": 13.5,
    "sg": 1.02,
    "al": 1,
}


def probe_row() -> dict:
    return PatientAssessment(**_CORE_PROBE).model_dump()


@router.get("/health", response_model=HealthResponse)
def health():
    try:
        return get_prediction_service().health()
    except (ArtifactLoadError, SchemaCompatibilityError) as exc:
        return {
            "status": "degraded",
            "model": "unavailable",
            "preprocessor": "unavailable",
            "shap": "unavailable",
            "schema_compatible": False,
            "detail": str(exc),
        }


@router.get("/health/live")
def liveness():
    """Is the process accepting requests? No dependencies are touched."""
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness():
    """Can this process actually score a row right now?

    A successful artifact load is not the same as a working service: the probe
    runs one inference **and** one SHAP explanation, with a timeout. An
    orchestrator that only checks "loaded once" cannot tell a broken bundle
    from a healthy one (TD-23).
    """
    try:
        service = await asyncio.to_thread(get_prediction_service)
        result = await asyncio.wait_for(
            asyncio.to_thread(service.predict_one, probe_row(), True),
            timeout=config.READINESS_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "checks": {"service": "timeout"},
                "detail": "readiness probe exceeded its timeout",
            },
        )
    except Exception as exc:  # noqa: BLE001 - every readiness failure is a 503
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "checks": {"service": "unavailable"},
                "detail": f"{type(exc).__name__}: {exc}",
            },
        )

    if result.get("prediction") is None or not result.get("shap_drivers"):
        return JSONResponse(
            status_code=503,
            content={
                "status": "not_ready",
                "checks": {
                    "service": "ready",
                    "inference": "failed",
                    "shap": "failed" if not result.get("shap_drivers") else "ok",
                },
                "detail": (
                    "the probe produced no prediction or no SHAP drivers; the "
                    "bundle cannot serve an explained screen"
                ),
            },
        )

    metadata = service.model_metadata()
    METRICS.set_model_info(metadata.get("version", "unknown"), service.score_kind)
    return {
        "status": "ready",
        "checks": {"service": "ready", "inference": "ok", "shap": "ok"},
        "model_version": metadata.get("version"),
        "score_kind": service.score_kind,
        "evidence_status": result.get("status"),
    }
