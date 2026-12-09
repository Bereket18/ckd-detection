from __future__ import annotations

from io import StringIO

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import TypeAdapter, ValidationError

import config
from api.dependencies import require_prediction_service
from api.schemas import (
    BatchPredictionResponse,
    PatientAssessment,
    PredictionResponse,
)
from src.services.clinical_prediction import ClinicalPredictionService
from src.services.metrics import METRICS


router = APIRouter(tags=["assessment"])
batch_adapter = TypeAdapter(list[PatientAssessment])


@router.post("/predict", response_model=PredictionResponse)
def predict(
    patient: PatientAssessment,
    service: ClinicalPredictionService = Depends(require_prediction_service),
):
    try:
        result = service.predict_one(patient.model_dump(), explain=True)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    if result["status"] != "ok":
        METRICS.record_abstention(result["status"])
    return result


@router.post("/predict/batch", response_model=BatchPredictionResponse)
async def predict_batch(
    request: Request,
    explain: bool = Query(default=False),
    service: ClinicalPredictionService = Depends(require_prediction_service),
):
    raw = await request.body()
    if len(raw) > config.MAX_BATCH_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=(
                f"batch payload is {len(raw)} bytes; the limit is "
                f"{config.MAX_BATCH_BYTES} (config.MAX_BATCH_BYTES)"
            ),
        )

    content_type = request.headers.get("content-type", "").split(";", 1)[0].lower()
    try:
        if content_type in {"text/csv", "application/csv"}:
            text = raw.decode("utf-8-sig")
            frame = pd.read_csv(StringIO(text))
            if len(frame) > config.MAX_BATCH_ROWS:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=(
                        f"batch has {len(frame)} rows; the limit is "
                        f"{config.MAX_BATCH_ROWS} (config.MAX_BATCH_ROWS)"
                    ),
                )
            # pandas keeps NaN in float columns even after DataFrame.where(...,
            # None), so a blank cell in a CSV reached Pydantic as NaN instead of
            # None. Literal fields then failed validation, and the error payload
            # itself carried a non-JSON NaN. Normalise per cell instead.
            rows = [
                {
                    key: None if pd.isna(value) else value
                    for key, value in record.items()
                }
                for record in frame.to_dict(orient="records")
            ]
            validated = batch_adapter.validate_python(rows)
        elif content_type == "application/json":
            payload = await request.json()
            rows = payload.get("patients") if isinstance(payload, dict) else payload
            if isinstance(rows, list) and len(rows) > config.MAX_BATCH_ROWS:
                raise HTTPException(
                    status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                    detail=(
                        f"batch has {len(rows)} rows; the limit is "
                        f"{config.MAX_BATCH_ROWS} (config.MAX_BATCH_ROWS)"
                    ),
                )
            validated = batch_adapter.validate_python(rows)
        else:
            raise HTTPException(
                status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                detail="Use application/json or text/csv for batch prediction.",
            )
        results = service.predict_batch(
            [patient.model_dump() for patient in validated],
            explain=explain,
        )
        for result in results:
            if result["status"] != "ok":
                METRICS.record_abstention(result["status"])
        return {"count": len(results), "results": results}
    except HTTPException:
        raise
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=exc.errors(),
        ) from exc
    except (UnicodeDecodeError, pd.errors.ParserError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
