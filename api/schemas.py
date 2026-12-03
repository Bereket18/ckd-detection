from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class PatientAssessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    age: float | None = Field(default=None, ge=0, le=120)
    bp: float | None = Field(default=None, ge=30, le=200)
    sg: float | None = Field(default=None, ge=1.0, le=1.03)
    al: float | None = Field(default=None, ge=0, le=5)
    su: float | None = Field(default=None, ge=0, le=5)
    bgr: float | None = Field(default=None, ge=0, le=600)
    bu: float | None = Field(default=None, ge=0, le=400)
    sc: float | None = Field(default=None, ge=0, le=80)
    sod: float | None = Field(default=None, ge=0, le=200)
    pot: float | None = Field(default=None, ge=0, le=50)
    hemo: float | None = Field(default=None, ge=0, le=25)
    pcv: float | None = Field(default=None, ge=0, le=60)
    wc: float | None = Field(default=None, ge=0, le=30000)
    rc: float | None = Field(default=None, ge=0, le=10)
    rbc: Literal["normal", "abnormal"] | None = None
    pc: Literal["normal", "abnormal"] | None = None
    pcc: Literal["present", "notpresent"] | None = None
    ba: Literal["present", "notpresent"] | None = None
    htn: Literal["yes", "no"] | None = None
    dm: Literal["yes", "no"] | None = None
    cad: Literal["yes", "no"] | None = None
    appet: Literal["good", "poor"] | None = None
    pe: Literal["yes", "no"] | None = None
    ane: Literal["yes", "no"] | None = None


class ShapDriver(BaseModel):
    feature: str
    value: float
    direction: Literal["raises_risk", "lowers_risk", "neutral"]


class EvidenceSummary(BaseModel):
    """What the policy saw, in the same terms the model schema uses."""

    provided: int = Field(ge=0)
    imputed: int = Field(ge=0)
    total: int = Field(gt=0)
    imputed_fraction: float = Field(ge=0.0, le=1.0)
    missing_fields: list[str]
    required_missing: list[str]


class PredictionResponse(BaseModel):
    # `status` and `evidence` are additive. `prediction`, `ckd_score` and
    # `risk_band` become null when the evidence policy abstains; a null is the
    # honest answer, not a missing implementation.
    status: Literal["ok", "low_evidence", "insufficient_data"]
    prediction: Literal["ckd", "notckd"] | None
    ckd_score: float | None = Field(default=None, ge=0.0, le=1.0)
    # "calibrated" means ckd_score is a post-hoc calibrated probability;
    # "uncalibrated" means the bundle predates calibration and the number is the
    # model's raw score. Null on abstention.
    score_kind: Literal["calibrated", "uncalibrated"] | None
    risk_band: Literal["LOW", "MODERATE", "HIGH"] | None
    evidence: EvidenceSummary
    abstention_reason: str | None
    imputed_fields: list[str]
    imputation_count: int
    shap_drivers: list[ShapDriver]
    explanation: str | None
    model: dict[str, Any]
    disclaimer: str


class BatchPredictionItem(BaseModel):
    status: Literal["ok", "low_evidence", "insufficient_data"]
    prediction: Literal["ckd", "notckd"] | None
    ckd_score: float | None = Field(default=None, ge=0.0, le=1.0)
    score_kind: Literal["calibrated", "uncalibrated"] | None
    risk_band: Literal["LOW", "MODERATE", "HIGH"] | None
    evidence: EvidenceSummary
    abstention_reason: str | None
    imputed_fields: list[str]
    imputation_count: int
    shap_drivers: list[ShapDriver]


class BatchPredictionResponse(BaseModel):
    count: int
    results: list[BatchPredictionItem]


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    model: str
    preprocessor: str
    shap: str
    schema_compatible: bool
    feature_count: int | None = None
    detail: str | None = None
