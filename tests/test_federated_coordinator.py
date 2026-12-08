"""Tests for the federated contract and coordinator.

The contract is a privacy boundary, so the tests are written as attacks and
mistakes it must refuse: an extra patient field, a non-finite coefficient, a
duplicate hospital, a schema that changes mid-round, a release below quorum,
and a small class cell that would identify too few patients. They also pin the
one number that decides whether a "federation" is meaningful: the aggregate is
weighted by local row counts, not a plain mean over hospitals.
"""

import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from src.federated.contract import (
    CONTRACT_VERSION,
    MIN_HOSPITALS,
    HospitalUpdate,
    LocalMetrics,
    pseudonymize,
    weighted_average,
)
from src.federated.coordinator import Coordinator, create_app

SCHEMA = "a" * 64
NOW = datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc)


def make_update(
    hospital_id="h-0000000000000001",
    round_id="round-1",
    *,
    coefficients=(0.5, -0.25),
    intercept=0.1,
    n_train_rows=100,
    n_positive=60,
    n_negative=40,
    local_metrics=None,
    schema=SCHEMA,
    n_features=None,
):
    return HospitalUpdate(
        contract_version=CONTRACT_VERSION,
        round_id=round_id,
        hospital_id=hospital_id,
        model_kind="logistic_regression",
        feature_schema_sha256=schema,
        n_features=n_features if n_features is not None else len(coefficients),
        coefficients=list(coefficients),
        intercept=intercept,
        n_train_rows=n_train_rows,
        n_positive=n_positive,
        n_negative=n_negative,
        local_metrics=local_metrics,
        submitted_at=NOW,
    )


def three_updates(round_id="round-1"):
    return [
        make_update(
            "h-0000000000000001",
            round_id,
            coefficients=(0.2, 0.4),
            intercept=0.0,
            n_train_rows=100,
            n_positive=60,
            local_metrics=LocalMetrics(n_evaluated=50, accuracy=0.8),
        ),
        make_update(
            "h-0000000000000002",
            round_id,
            coefficients=(0.6, 0.2),
            intercept=0.2,
            n_train_rows=300,
            n_positive=180,
            n_negative=120,
            local_metrics=LocalMetrics(n_evaluated=150, accuracy=0.9),
        ),
        make_update(
            "h-0000000000000003",
            round_id,
            coefficients=(1.0, 0.0),
            intercept=0.4,
            n_train_rows=200,
            n_positive=120,
            n_negative=80,
            local_metrics=LocalMetrics(n_evaluated=100, accuracy=0.7),
        ),
    ]


# -- contract ---------------------------------------------------------------
def test_pseudonyms_are_stable_per_salt_and_not_the_site_name():
    first = pseudonymize("St. Paul's Hospital", "salt-a")
    assert first == pseudonymize("St. Paul's Hospital", "salt-a")
    assert first.startswith("h-") and len(first) == 18
    assert "Paul" not in first
    assert first != pseudonymize("St. Paul's Hospital", "salt-b")


def test_pseudonymize_requires_a_salt_and_a_name():
    with pytest.raises(ValueError):
        pseudonymize("site", "")
    with pytest.raises(ValueError):
        pseudonymize("  ", "salt")


def test_an_update_cannot_carry_an_unknown_field():
    payload = make_update().model_dump()
    payload["patient_rows"] = [{"age": 55}]

    with pytest.raises(ValidationError):
        HospitalUpdate(**payload)


def test_an_update_rejects_non_finite_parameters():
    with pytest.raises(ValidationError):
        make_update(coefficients=(float("nan"), 0.0))
    with pytest.raises(ValidationError):
        make_update(intercept=float("inf"))


def test_an_update_rejects_a_shape_that_does_not_match_n_features():
    with pytest.raises(ValidationError):
        make_update(coefficients=(0.5, -0.25), n_features=3)


def test_an_update_rejects_counts_that_do_not_add_up():
    with pytest.raises(ValidationError):
        make_update(n_train_rows=100, n_positive=70, n_negative=40)


def test_an_update_requires_a_timezone():
    payload = make_update().model_dump()
    payload["submitted_at"] = datetime(2026, 12, 8, 12, 0)

    with pytest.raises(ValidationError):
        HospitalUpdate(**payload)


def test_metrics_cannot_be_reported_for_zero_evaluated_rows():
    with pytest.raises(ValidationError):
        LocalMetrics(n_evaluated=0, accuracy=0.9)


def test_weighted_average_is_weighted_not_a_plain_mean():
    assert weighted_average([(0.2, 100), (0.6, 300)]) == pytest.approx(0.5)
    assert weighted_average([(0.9, 0)]) is None
    assert weighted_average([]) is None


# -- coordinator rules ------------------------------------------------------
def test_a_round_needs_a_quorum_before_it_releases_anything():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    for update in three_updates()[: MIN_HOSPITALS - 1]:
        coordinator.submit(update)

    with pytest.raises(Exception) as excinfo:
        coordinator.aggregate("round-1")
    assert "quorum not met" in str(excinfo.value)

    coordinator.submit(three_updates()[MIN_HOSPITALS - 1])
    model = coordinator.aggregate("round-1")
    assert model.hospitals == MIN_HOSPITALS


def test_the_global_model_is_weighted_by_local_row_counts():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    for update in three_updates():
        coordinator.submit(update)

    model = coordinator.aggregate("round-1")

    # 600 rows total: (0.2*100 + 0.6*300 + 1.0*200) / 600 = 0.666...
    assert model.coefficients[0] == pytest.approx((0.2 * 100 + 0.6 * 300 + 1.0 * 200) / 600)
    assert model.intercept == pytest.approx((0.0 * 100 + 0.2 * 300 + 0.4 * 200) / 600)
    assert model.total_rows == 600
    assert model.positive_rows == 360
    assert model.negative_rows == 240
    assert model.metrics.accuracy == pytest.approx(
        (0.8 * 50 + 0.9 * 150 + 0.7 * 100) / 300
    )


def test_small_class_cells_are_suppressed_not_published():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    # 9 positives in total, below the small-cell floor.
    for index in range(MIN_HOSPITALS):
        coordinator.submit(
            make_update(
                f"h-{index:016x}",
                "round-1",
                n_train_rows=100,
                n_positive=3,
                n_negative=97,
            )
        )

    model = coordinator.aggregate("round-1")

    assert model.positive_rows is None
    assert model.negative_rows is None
    assert "class_counts" in model.suppressed


def test_metrics_are_withheld_when_too_few_sites_report_them():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    updates = three_updates()
    for update in updates[: MIN_HOSPITALS - 1]:
        coordinator.submit(update)
    no_metrics = make_update(
        "h-0000000000000003",
        "round-1",
        n_train_rows=200,
        n_positive=120,
        n_negative=80,
        local_metrics=None,
    )
    coordinator.submit(no_metrics)

    model = coordinator.aggregate("round-1")

    assert model.metrics is None
    assert "local_metrics" in model.suppressed


def test_a_duplicate_hospital_is_refused():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    update = three_updates()[0]
    coordinator.submit(update)

    with pytest.raises(Exception) as excinfo:
        coordinator.submit(update)
    assert "already submitted" in str(excinfo.value)


def test_a_schema_change_mid_round_is_refused():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    coordinator.submit(three_updates()[0])

    with pytest.raises(Exception) as excinfo:
        coordinator.submit(make_update("h-0000000000000002", schema="b" * 64))
    assert "schema" in str(excinfo.value)


def test_submissions_are_refused_after_aggregation():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    for update in three_updates():
        coordinator.submit(update)
    coordinator.aggregate("round-1")

    with pytest.raises(Exception) as excinfo:
        coordinator.submit(make_update("h-0000000000000004"))
    assert "already aggregated" in str(excinfo.value)


def test_aggregation_is_idempotent_and_get_model_requires_it():
    coordinator = Coordinator()
    coordinator.create_round("round-1")
    for update in three_updates():
        coordinator.submit(update)

    with pytest.raises(Exception):
        coordinator.get_model("round-1")

    first = coordinator.aggregate("round-1")
    second = coordinator.aggregate("round-1")
    assert first == second
    assert coordinator.get_model("round-1") == first


# -- HTTP surface -----------------------------------------------------------
@pytest.fixture
def client():
    return TestClient(create_app(Coordinator()))


def test_http_round_trip(client):
    created = client.post("/federated/rounds", json={"round_id": "round-1"})
    assert created.status_code == 201

    for update in three_updates():
        submitted = client.post(
            "/federated/rounds/round-1/updates", json=update.model_dump(mode="json")
        )
        assert submitted.status_code == 200, submitted.text

    status = client.get("/federated/rounds/round-1").json()
    assert status["hospitals"] == 3
    assert status["state"] == "open"

    aggregated = client.post("/federated/rounds/round-1/aggregate")
    assert aggregated.status_code == 200, aggregated.text
    model = aggregated.json()
    assert model["hospitals"] == 3
    assert len(model["coefficients"]) == 2

    fetched = client.get("/federated/rounds/round-1/model")
    assert fetched.status_code == 200
    assert fetched.json()["coefficients"] == model["coefficients"]


def test_http_rejects_a_body_round_that_differs_from_the_path(client):
    client.post("/federated/rounds", json={"round_id": "round-1"})
    update = make_update(round_id="round-2")

    response = client.post(
        "/federated/rounds/round-1/updates", json=update.model_dump(mode="json")
    )

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "round_id_mismatch"


def test_http_rejects_unknown_fields_and_unknown_rounds(client):
    client.post("/federated/rounds", json={"round_id": "round-1"})
    payload = make_update().model_dump(mode="json")
    payload["notes"] = "patient asked about diet"

    rejected = client.post("/federated/rounds/round-1/updates", json=payload)
    assert rejected.status_code == 422

    missing = client.get("/federated/rounds/not-a-round")
    assert missing.status_code == 404
    assert missing.json()["detail"]["code"] == "unknown_round"


def test_http_health_states_what_the_service_is_not(client):
    body = client.get("/federated/health").json()

    assert body["contract_version"] == CONTRACT_VERSION
    assert body["authenticated"] is False
    assert body["persistent"] is False
