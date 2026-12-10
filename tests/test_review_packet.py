"""Clinician review packet tests.

The packet is the first route that renders a patient summary, so the tests
cover three things the other endpoints never had to prove: that an abstention
cannot be dressed up as a result, that model-generated text cannot inject
markup, and that the clinician gate actually stands in front of the route.
"""

import json
import logging
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

import config
from api.dependencies import require_prediction_service
from api.main import app
from src.data.load_tabular import fetch_uci_ckd
from src.data.preprocess import prepare_tabular
from src.models.tabular_model import CANDIDATES, _to_binary_target
from src.services import auth
from src.services.clinical_prediction import ClinicalPredictionService
from src.services.review_packet import render_packet
from src.services.metrics import METRICS
from tests.support import FileWriteWatcher

FEATURES = tuple(config.FEATURE_COLUMNS)
CORE_ROW = {"age": 55, "bp": 80, "sc": 1.2, "hemo": 13.5, "sg": 1.02, "al": 1}


@pytest.fixture(autouse=True)
def clean_metrics():
    METRICS.reset()
    yield
    METRICS.reset()


@pytest.fixture(scope="module")
def service():
    X_train, _, y_train, _, preprocessor = prepare_tabular(fetch_uci_ckd())
    model = CANDIDATES["logistic_regression"].fit(X_train, _to_binary_target(y_train))
    return ClinicalPredictionService.from_components(
        model, preprocessor, background=X_train
    )


@pytest.fixture
def tokens(monkeypatch):
    monkeypatch.setenv(
        auth.ENV_VAR, json.dumps({"c" * 40: "clinician", "v" * 40: "viewer"})
    )


@pytest.fixture
def client(service, tokens):
    app.dependency_overrides[require_prediction_service] = lambda: service
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


CLINICIAN = {"Authorization": "Bearer " + "c" * 40}


def base_result(**overrides):
    result = {
        "status": "ok",
        "prediction": "ckd",
        "ckd_score": 0.95,
        "score_kind": "calibrated",
        "risk_band": "HIGH",
        "evidence": {
            "provided": 6,
            "imputed": 18,
            "total": 24,
            "imputed_fraction": 0.75,
            "missing_fields": [],
            "required_missing": [],
        },
        "abstention_reason": None,
        "imputed_fields": [],
        "shap_drivers": [
            {"feature": "sc", "value": 0.5, "direction": "raises_risk"}
        ],
        "explanation": "Serum creatinine raises risk.",
        "model": {"name": "logistic_regression", "version": "abc123"},
        "disclaimer": "Research prototype, not a diagnosis.",
    }
    result.update(overrides)
    return result


# ---------------------------------------------------------------------------
# Renderer
# ---------------------------------------------------------------------------

def test_an_abstention_is_presented_as_an_abstention():
    abstained = base_result(
        status="insufficient_data",
        prediction=None,
        ckd_score=None,
        score_kind=None,
        risk_band=None,
        abstention_reason="missing core fields: serum creatinine",
    )

    html = render_packet(abstained, {field: None for field in FEATURES})

    assert "Risk band:" not in html
    assert "P(CKD)" not in html
    assert "Priority clinician review" not in html
    assert "No band and no score were produced." in html
    assert "missing core fields: serum creatinine" in html


def test_a_scored_row_shows_band_score_and_drivers():
    html = render_packet(base_result(), CORE_ROW)

    assert "Risk band: HIGH" in html
    assert "P(CKD) = 0.950" in html
    assert "not a diagnosis" in html
    assert "Serum creatinine raises risk." in html
    assert "Serum creatinine (mg/dL)" in html


def test_low_evidence_says_the_band_is_capped():
    html = render_packet(
        base_result(status="low_evidence", risk_band="MODERATE", ckd_score=0.61),
        CORE_ROW,
    )

    assert "Risk band: MODERATE" in html
    assert "capped at MODERATE" in html


def test_model_text_cannot_inject_markup():
    hostile = base_result(
        explanation="<img src=x onerror=alert(1)>",
        shap_drivers=[{"feature": "<script>alert(1)</script>", "direction": "raises_risk"}],
    )
    patient = dict(CORE_ROW, age=55)

    html = render_packet(hostile, patient)

    assert "<script>" not in html
    assert "<img" not in html
    assert "&lt;script&gt;" in html


def test_the_packet_has_no_scripts_links_or_external_assets():
    html = render_packet(base_result(), CORE_ROW)

    assert "<script" not in html
    assert "<link" not in html
    assert "http://" not in html
    assert "https://" not in html


def test_the_inputs_table_marks_imputed_fields():
    html = render_packet(base_result(imputed_fields=["bp"]), CORE_ROW)

    assert "<td>imputed</td>" in html
    assert "<td>provided</td>" in html


# ---------------------------------------------------------------------------
# Route
# ---------------------------------------------------------------------------

def test_the_packet_requires_a_clinician_role(client):
    assert client.post("/review/packet", json=CORE_ROW).status_code == 401
    assert (
        client.post(
            "/review/packet", json=CORE_ROW, headers={"Authorization": "Bearer " + "v" * 40}
        ).status_code
        == 403
    )


def test_the_packet_refuses_to_run_without_configuration(monkeypatch, tokens):
    monkeypatch.delenv(auth.ENV_VAR, raising=False)
    app.dependency_overrides[require_prediction_service] = lambda: object()
    try:
        response = TestClient(app).post("/review/packet", json=CORE_ROW)
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503


def test_a_clinician_gets_a_printable_packet(client):
    response = client.post(
        "/review/packet", json=CORE_ROW, headers=CLINICIAN
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert response.headers["cache-control"] == "no-store"
    assert "ckd-review-" in response.headers["content-disposition"]
    assert "Clinician review packet" in response.text
    assert "Not a diagnosis" in response.text


def test_an_abstained_request_produces_no_band(client):
    response = client.post(
        "/review/packet", json={field: None for field in FEATURES}, headers=CLINICIAN
    )

    assert response.status_code == 200
    assert "No band and no score were produced." in response.text
    assert "HIGH" not in response.text


def test_packet_generation_writes_no_file(client):
    with FileWriteWatcher() as watcher:
        response = client.post("/review/packet", json=CORE_ROW, headers=CLINICIAN)

    assert response.status_code == 200
    assert watcher.writes == [], f"packet generation wrote {watcher.writes}"


def test_an_abstained_packet_is_counted_in_metrics(client):
    client.post(
        "/review/packet", json={field: None for field in FEATURES}, headers=CLINICIAN
    )

    assert 'ethiockd_abstentions_total{status="insufficient_data"} 1' in (
        client.get("/metrics").text
    )


def test_the_packet_is_audited_as_an_allowed_decision(client, caplog):
    caplog.set_level(logging.INFO, logger="ethiockd.audit")

    client.post(
        "/review/packet",
        json=CORE_ROW,
        headers={**CLINICIAN, "X-Request-ID": "packet-audit"},
    )

    records = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "ethiockd.audit"
        and json.loads(record.getMessage()).get("request_id") == "packet-audit"
    ]
    assert [record["event"] for record in records] == ["auth.allowed"]
    assert records[0]["action"] == "/review/packet"
    assert "c" * 40 not in json.dumps(records)
