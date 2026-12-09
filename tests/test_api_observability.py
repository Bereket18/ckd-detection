"""Tests for the deployment-facing API surface.

These cover the pieces an orchestrator and an operator rely on: a request ID on
every response, access logs that cannot carry patient values, a readiness probe
that actually runs inference and SHAP, bounded batch input, and metrics that
describe what happened. The clinical contract itself is covered by
tests/test_api_contract.py with a real trained model; here a fake service keeps
the tests fast and makes failures unambiguous.
"""

import logging
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

import config
from api.dependencies import require_prediction_service
from api.main import app
from api.routes import health as health_routes
from api.schemas import PatientAssessment
from src.services.metrics import METRICS

CORE_ROW = {"age": 55, "bp": 80, "sc": 1.2, "hemo": 13.5, "sg": 1.02, "al": 1}


def prediction(status="ok"):
    abstained = status == "insufficient_data"
    return {
        "status": status,
        "prediction": None if abstained else "ckd",
        "ckd_score": None if abstained else 0.71,
        "score_kind": None if abstained else "calibrated",
        "risk_band": None if abstained else "HIGH",
        "evidence": {
            "provided": 6,
            "imputed": 18,
            "total": 24,
            "imputed_fraction": 0.75,
            "missing_fields": [],
            "required_missing": [],
        },
        "abstention_reason": "missing core evidence" if abstained else None,
        "imputed_fields": [],
        "imputation_count": 0,
        "shap_drivers": [
            {"feature": "sc", "value": 0.5, "direction": "raises_risk"}
        ],
        "explanation": "Serum creatinine raises risk.",
        "model": {"name": "fake", "version": "abc123"},
        "disclaimer": "Research prototype, not a diagnosis.",
    }


class FakeService:
    score_kind = "calibrated"

    def __init__(self, status="ok", error=None):
        self.status = status
        self.error = error
        self.calls = 0

    def predict_one(self, patient, explain=True, top_n=3):
        self.calls += 1
        if self.error:
            raise self.error
        return prediction(self.status)

    def predict_batch(self, rows, explain=False, top_n=3):
        return [prediction(self.status) for _ in rows]

    def model_metadata(self):
        return {"version": "abc123", "name": "fake"}


@pytest.fixture(autouse=True)
def clean_metrics():
    METRICS.reset()
    yield
    METRICS.reset()


@pytest.fixture
def fake():
    service = FakeService()
    app.dependency_overrides[require_prediction_service] = lambda: service
    yield service
    app.dependency_overrides.clear()


@pytest.fixture
def client(fake):
    return TestClient(app)


def test_every_response_carries_a_request_id(client):
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.headers["x-request-id"]


def test_a_safe_incoming_request_id_is_reused(client):
    response = client.get("/health/live", headers={"X-Request-ID": "ticket-42"})
    assert response.headers["x-request-id"] == "ticket-42"


def test_an_unsafe_request_id_is_replaced(client):
    response = client.get(
        "/health/live", headers={"X-Request-ID": "abc\nforged log line"}
    )
    assert response.headers["x-request-id"] != "abc\nforged log line"
    assert len(response.headers["x-request-id"]) == 32


def test_access_logs_contain_the_route_but_not_the_payload(client, caplog):
    caplog.set_level(logging.INFO, logger="ethiockd.access")

    client.post("/predict", json=CORE_ROW, headers={"X-Request-ID": "test-log"})

    records = [record.getMessage() for record in caplog.records]
    assert records
    joined = "\n".join(records)
    assert '"route":"/predict"' in joined
    assert '"request_id":"test-log"' in joined
    # The row is not in the log, and neither is its most distinctive value.
    assert "hemo" not in joined
    assert "13.5" not in joined


def test_metrics_count_requests_abstentions_and_latency(client, fake):
    fake.status = "low_evidence"
    client.post("/predict", json=CORE_ROW)
    client.post("/predict", json=CORE_ROW)

    text = client.get("/metrics").text

    assert (
        'ethiockd_http_requests_total{method="POST",route="/predict",status="200"} 2'
        in text
    )
    assert 'ethiockd_http_request_duration_seconds_count{method="POST",route="/predict"} 2' in text
    assert 'ethiockd_abstentions_total{status="low_evidence"} 2' in text


def test_metrics_do_not_use_a_url_or_patient_value_as_a_label(client):
    client.post("/predict", json=CORE_ROW)

    text = client.get("/metrics").text

    assert "55" not in text
    assert "/predict" in text


def test_readiness_runs_a_real_inference_and_shap_call(monkeypatch):
    service = FakeService()
    monkeypatch.setattr(health_routes, "get_prediction_service", lambda: service)

    response = TestClient(app).get("/health/ready")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ready"
    assert body["checks"] == {"service": "ready", "inference": "ok", "shap": "ok"}
    assert service.calls == 1
    assert 'ethiockd_model_info{score_kind="calibrated",version="abc123"} 1' in (
        TestClient(app).get("/metrics").text
    )


def test_readiness_fails_when_inference_fails(monkeypatch):
    service = FakeService(error=RuntimeError("bundle exploded"))
    monkeypatch.setattr(health_routes, "get_prediction_service", lambda: service)

    response = TestClient(app).get("/health/ready")

    assert response.status_code == 503
    assert response.json()["status"] == "not_ready"


def test_readiness_fails_when_there_are_no_shap_drivers(monkeypatch):
    class NoShap(FakeService):
        def predict_one(self, patient, explain=True, top_n=3):
            result = prediction()
            result["shap_drivers"] = []
            return result

    service = NoShap()
    monkeypatch.setattr(health_routes, "get_prediction_service", lambda: service)

    response = TestClient(app).get("/health/ready")

    assert response.status_code == 503
    assert response.json()["checks"]["shap"] == "failed"


def test_the_readiness_probe_is_a_complete_request():
    """Every feature key, as the service requires -- unknown fields as null."""
    row = health_routes.probe_row()

    assert set(row) == set(PatientAssessment.model_fields)
    assert all(row[field] is None for field in set(row) - set(CORE_ROW))
    assert all(row[field] == value for field, value in CORE_ROW.items())


def test_liveness_does_not_touch_the_model(client):
    # The client fixture overrides the dependency, but liveness must not call it
    # at all; a fake that explodes proves it.
    app.dependency_overrides[require_prediction_service] = lambda: (_ for _ in ()).throw(
        RuntimeError("should not be called")
    )
    response = TestClient(app).get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive"}


def test_batch_row_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_BATCH_ROWS", 2)

    response = client.post("/predict/batch", json=[CORE_ROW, CORE_ROW, CORE_ROW])

    assert response.status_code == 413
    assert "row" in response.json()["detail"]


def test_batch_byte_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_BATCH_BYTES", 10)

    response = client.post("/predict/batch", json=[CORE_ROW])

    assert response.status_code == 413
    assert "bytes" in response.json()["detail"]


def test_csv_batch_row_limit_is_enforced(client, monkeypatch):
    monkeypatch.setattr(config, "MAX_BATCH_ROWS", 1)
    csv = "age,bp,sc,hemo,sg,al\n55,80,1.2,13.5,1.02,1\n60,85,1.1,14.0,1.01,0\n"

    response = client.post(
        "/predict/batch", content=csv, headers={"content-type": "text/csv"}
    )

    assert response.status_code == 413
