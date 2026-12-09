"""HTTP contract tests for the clinical API.

Before this file the routes had no automated caller. The all-null -> HIGH
failure was reproducible only by hand, which is why it stayed live through an
audit that already recorded it. These tests call the real app through
``TestClient`` and a real trained model, so they need no ``saved_models/``
bundle and pass on a clean checkout.

The contract they pin down:

- an empty or core-incomplete row returns ``insufficient_data``, no prediction
  and no band, and the model is never called;
- a core-complete row returns a band and an evidence summary;
- a half-imputed row is scored but cannot present a HIGH band;
- batch JSON and CSV apply the same policy per row;
- malformed input is a 422, not a silent imputation.
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import config
from api.dependencies import require_prediction_service
from src.data.load_tabular import fetch_uci_ckd
from src.data.preprocess import prepare_tabular
from src.models.tabular_model import CANDIDATES, _to_binary_target
from src.services.clinical_prediction import ClinicalPredictionService
from src.services.evidence_policy import (
    CORE_PANEL,
    STATUS_INSUFFICIENT,
    STATUS_LOW_EVIDENCE,
    STATUS_OK,
)

FEATURES = tuple(config.FEATURE_COLUMNS)
CORE = set(CORE_PANEL)
NON_CORE = tuple(field for field in FEATURES if field not in CORE)
ALL_NULL = {field: None for field in FEATURES}


@pytest.fixture(scope="module")
def service():
    """A real model on the committed UCI data -- no saved artifacts required."""
    X_train, _, y_train, _, preprocessor = prepare_tabular(fetch_uci_ckd())
    model = CANDIDATES["logistic_regression"].fit(X_train, _to_binary_target(y_train))
    return ClinicalPredictionService.from_components(
        model, preprocessor, background=X_train
    )


@pytest.fixture(scope="module")
def client(service):
    from api.main import app
    import api.routes.health as health_route

    app.dependency_overrides[require_prediction_service] = lambda: service
    original_health_loader = health_route.get_prediction_service
    health_route.get_prediction_service = lambda: service
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        health_route.get_prediction_service = original_health_loader
        app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def complete_payload():
    """One real, fully-observed UCI row in the API's canonical shape."""
    raw = fetch_uci_ckd()
    row = raw.dropna(subset=config.FEATURE_COLUMNS).iloc[0]
    payload = {}
    for field in FEATURES:
        value = row[field]
        if pd.isna(value):
            payload[field] = None
        elif field in config.NUMERIC_COLUMNS:
            payload[field] = float(value)
        else:
            payload[field] = str(value).strip().lower()
    return payload


# ---------------------------------------------------------------------------
# Single assessment: abstention is the default for thin evidence
# ---------------------------------------------------------------------------

def test_empty_body_abstains_without_a_band(client):
    response = client.post("/predict", json={})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == STATUS_INSUFFICIENT
    assert body["prediction"] is None
    assert body["ckd_score"] is None
    assert body["score_kind"] is None
    assert body["risk_band"] is None
    assert body["imputation_count"] == len(FEATURES)
    assert body["shap_drivers"] == []
    assert body["explanation"] is None
    assert "No patient measurements" in body["abstention_reason"]


def test_one_field_abstains_and_names_the_missing_core_panel(client):
    response = client.post("/predict", json={"age": 50})

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == STATUS_INSUFFICIENT
    assert body["prediction"] is None
    assert body["risk_band"] is None
    assert body["evidence"]["provided"] == 1
    assert set(body["evidence"]["required_missing"]) == CORE - {"age"}


def test_the_model_is_never_called_for_an_abstention(client, service, monkeypatch):
    def boom(*args, **kwargs):
        raise AssertionError("model must not be called when evidence is insufficient")

    monkeypatch.setattr(service.model, "predict", boom)
    monkeypatch.setattr(service.model, "predict_proba", boom)

    response = client.post("/predict", json=ALL_NULL)

    assert response.status_code == 200
    assert response.json()["status"] == STATUS_INSUFFICIENT


def test_a_complete_row_returns_ok_with_an_evidence_summary(client, complete_payload):
    response = client.post("/predict", json=complete_payload)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == STATUS_OK
    assert body["prediction"] in {"ckd", "notckd"}
    assert body["risk_band"] in {"LOW", "MODERATE", "HIGH"}
    # The in-test service has no calibrator, so it must say so rather than imply
    # that a raw score is a probability.
    assert body["score_kind"] == "uncalibrated"
    assert body["evidence"] == {
        "provided": len(FEATURES),
        "imputed": 0,
        "total": len(FEATURES),
        "imputed_fraction": 0.0,
        "missing_fields": [],
        "required_missing": [],
    }
    assert body["abstention_reason"] is None
    assert len(body["shap_drivers"]) == 3


def test_a_half_imputed_row_is_scored_but_cannot_be_high(client, complete_payload):
    payload = dict(complete_payload)
    for field in NON_CORE[:12]:
        payload[field] = None

    response = client.post("/predict", json=payload)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == STATUS_LOW_EVIDENCE
    assert body["prediction"] is not None
    assert body["evidence"]["imputed"] == 12
    assert body["evidence"]["imputed_fraction"] == pytest.approx(0.5)
    assert body["risk_band"] != "HIGH"
    assert "capped at MODERATE" in body["abstention_reason"]


def test_low_evidence_caps_a_high_band_at_moderate(service):
    """The cap is deterministic even when the model is confident."""
    imputed = list(NON_CORE[:12])
    decision = service.evidence_policy.assess(imputed, service.feature_columns)
    assert decision.status == STATUS_LOW_EVIDENCE

    scored = service._scored(decision, imputed, prediction=1, probability=0.9, drivers=[])
    assert scored["prediction"] == "ckd"
    assert scored["risk_band"] == "MODERATE"


def test_ok_evidence_keeps_a_high_band(service):
    decision = service.evidence_policy.assess([], service.feature_columns)
    assert decision.status == STATUS_OK

    scored = service._scored(decision, [], prediction=1, probability=0.9, drivers=[])
    assert scored["risk_band"] == "HIGH"
    assert scored["score_kind"] == "uncalibrated"


def test_a_calibrated_service_marks_the_score_and_bands_it(service):
    from src.models.calibration import fit_calibrator

    calibrator, _ = fit_calibrator(
        [0.05, 0.2, 0.4, 0.6, 0.8, 0.95] * 30,
        [0, 0, 0, 1, 1, 1] * 30,
        method="sigmoid",
    )
    calibrated = ClinicalPredictionService.from_components(
        service.model,
        service.preprocessor,
        background=service.background,
        calibrator=calibrator,
    )

    decision = calibrated.evidence_policy.assess([], calibrated.feature_columns)
    scored = calibrated._scored(decision, [], prediction=1, probability=0.9, drivers=[])

    assert scored["score_kind"] == "calibrated"
    assert scored["ckd_score"] != pytest.approx(0.9)
    assert scored["risk_band"] == "HIGH"
    assert calibrated.model_metadata()["score_kind"] == "calibrated"


# ---------------------------------------------------------------------------
# Batch: the policy is per row, not per request
# ---------------------------------------------------------------------------

def test_batch_json_scores_one_row_and_abstains_on_the_other(client, complete_payload):
    response = client.post(
        "/predict/batch",
        json={"patients": [complete_payload, {}]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    good, empty = body["results"]
    assert good["status"] == STATUS_OK
    assert good["prediction"] is not None
    assert empty["status"] == STATUS_INSUFFICIENT
    assert empty["prediction"] is None
    assert empty["risk_band"] is None


def test_batch_csv_applies_the_same_policy(client, complete_payload):
    frame = pd.DataFrame(
        [complete_payload, {field: None for field in FEATURES}],
        columns=list(FEATURES),
    )
    csv_text = frame.to_csv(index=False)

    response = client.post(
        "/predict/batch",
        content=csv_text,
        headers={"content-type": "text/csv"},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["count"] == 2
    assert body["results"][0]["status"] == STATUS_OK
    assert body["results"][1]["status"] == STATUS_INSUFFICIENT


def test_batch_rejects_an_unsupported_content_type(client):
    response = client.post(
        "/predict/batch",
        content="whatever",
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 415


# ---------------------------------------------------------------------------
# Validation still fails loudly rather than imputing nonsense
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "payload",
    [
        {"age": 500},
        {"bp": 5},
        {"rbc": "maybe"},
        {"bogus": 1},
    ],
)
def test_invalid_input_is_422(client, payload):
    response = client.post("/predict", json=payload)
    assert response.status_code == 422


# ---------------------------------------------------------------------------
# Read-only endpoints
# ---------------------------------------------------------------------------

def test_health_reports_a_ready_service(client):
    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["schema_compatible"] is True
    assert body["feature_count"] == len(FEATURES)


def test_readiness_scores_a_row_with_the_real_service(client):
    """The probe must be a valid request, not just a dict of core fields.

    A partial probe failed readiness in the built image while /health reported
    a loaded bundle, because the service requires every feature key. This test
    runs the real service, so that mismatch cannot ship again.
    """
    response = client.get("/health/ready")

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["checks"]["inference"] == "ok"
    assert body["checks"]["shap"] == "ok"
    assert body["model_version"]


def test_model_metadata_does_not_leak_filesystem_paths(client):
    response = client.get("/model")

    assert response.status_code == 200
    body = response.json()
    assert body["feature_count"] == len(FEATURES)
    assert "saved_models" not in response.text
    assert "C:\\" not in response.text
    assert body["artifacts"] == {}
