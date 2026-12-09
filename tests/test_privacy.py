"""Privacy contract tests.

Two claims are easy to make in prose and easy to break in code: that the notice
matches what the service does, and that a prediction persists nothing. These
tests check both against the real service -- not a fake -- and fail if a future
change starts writing request data to disk.
"""

import builtins
import hashlib
import io
import os
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

import config
from api.dependencies import require_prediction_service
from src.data.load_tabular import fetch_uci_ckd
from src.data.preprocess import prepare_tabular
from src.models.tabular_model import CANDIDATES, _to_binary_target
from src.services import privacy
from src.services.clinical_prediction import ClinicalPredictionService

ROOT = Path(__file__).resolve().parents[1]
FEATURES = tuple(config.FEATURE_COLUMNS)
CORE = {"age": 55, "bp": 80, "sc": 1.2, "hemo": 13.5, "sg": 1.02, "al": 1}


@pytest.fixture(scope="module")
def service():
    """A real model on committed UCI data, so a clean checkout can run this."""
    X_train, _, y_train, _, preprocessor = prepare_tabular(fetch_uci_ckd())
    model = CANDIDATES["logistic_regression"].fit(X_train, _to_binary_target(y_train))
    return ClinicalPredictionService.from_components(
        model, preprocessor, background=X_train
    )


@pytest.fixture(scope="module")
def client(service):
    from api.main import app

    app.dependency_overrides[require_prediction_service] = lambda: service
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture(scope="module")
def complete_row():
    raw = fetch_uci_ckd()
    row = raw.dropna(subset=list(FEATURES)).iloc[0]
    payload = {}
    for field in FEATURES:
        value = row[field]
        if field in config.NUMERIC_COLUMNS:
            payload[field] = float(value)
        else:
            payload[field] = str(value).strip().lower()
    return payload


class FileWriteWatcher:
    """Record any attempt to open a file for writing.

    ``open``, ``io.open`` and ``os.open`` are all patched because libraries use
    different doors. Reads are allowed; the claim under test is only that a
    prediction writes nothing.
    """

    def __init__(self):
        self.writes: list[tuple[str, str]] = []

    def __enter__(self):
        self._open = builtins.open
        self._io_open = io.open
        self._os_open = os.open

        def tracked_open(file, mode="r", *args, **kwargs):
            if any(flag in mode for flag in ("w", "a", "x", "+")):
                self.writes.append((str(file), mode))
            return self._open(file, mode, *args, **kwargs)

        def tracked_io_open(file, mode="r", *args, **kwargs):
            if any(flag in mode for flag in ("w", "a", "x", "+")):
                self.writes.append((str(file), mode))
            return self._io_open(file, mode, *args, **kwargs)

        def tracked_os_open(path, flags, *args, **kwargs):
            write_flags = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC
            if flags & write_flags:
                self.writes.append((str(path), f"flags={flags}"))
            return self._os_open(path, flags, *args, **kwargs)

        builtins.open = tracked_open
        io.open = tracked_io_open
        os.open = tracked_os_open
        return self

    def __exit__(self, *exc_info):
        builtins.open = self._open
        io.open = self._io_open
        os.open = self._os_open
        return False


def tree_digest(root: Path) -> dict[str, str]:
    """Relative path -> sha256 for every file under ``root`` (empty if absent)."""
    if not root.exists():
        return {}
    digest = {}
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        digest[path.relative_to(root).as_posix()] = hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
    return digest


def snapshot(path: Path):
    """Directory trees by content hash; single files by mtime and size."""
    if path.is_dir():
        return tree_digest(path)
    stat = path.stat()
    return (stat.st_mtime_ns, stat.st_size)


def test_the_notice_is_served_and_declares_no_persistence(client):
    response = client.get("/privacy")

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == privacy.NOTICE_VERSION
    assert body["effective_date"] == privacy.EFFECTIVE_DATE
    assert body["no_persistence"] is True
    assert body["status"] == "draft for ethics and legal review"
    assert body["summary"]
    assert any("not written to disk" in line for line in body["summary"])
    # Gaps are stated, not left for a reader to discover.
    assert any("Authentication" in gap for gap in body["not_implemented"])
    assert "not a medical device" in body["disclaimer"].lower()


def test_the_document_matches_the_served_facts():
    text = (ROOT / privacy.NOTICE_DOCUMENT).read_text(encoding="utf-8")
    flat = " ".join(text.split()).lower()

    assert f"version {privacy.NOTICE_VERSION}".lower() in flat
    assert privacy.EFFECTIVE_DATE in flat
    assert "not a medical device" in flat
    assert "no authentication" in flat
    assert "consent" in flat
    # Every gap the endpoint names is also in the readable notice; this checks
    # the five topics rather than the exact wording, which is allowed to differ.
    for topic in ("consent", "authentication", "deletion", "tls", "retention"):
        assert topic in flat


def test_the_retention_policy_document_exists():
    path = ROOT / privacy.RETENTION_DOCUMENT

    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert "no persistence" in text.lower()
    assert "Access log line" in text


def test_the_write_watcher_catches_a_write(tmp_path):
    """Prove the guard is not vacuous, or the no-write tests prove nothing."""
    target = tmp_path / "probe.txt"

    with FileWriteWatcher() as watcher:
        target.write_text("x", encoding="utf-8")

    assert watcher.writes
    assert any(str(target) in path for path, _ in watcher.writes)


def test_a_single_prediction_writes_no_file(client, complete_row):
    with FileWriteWatcher() as watcher:
        response = client.post("/predict", json=complete_row)

    assert response.status_code == 200
    assert watcher.writes == [], f"prediction wrote {watcher.writes}"


def test_a_batch_prediction_writes_no_file(client, complete_row):
    with FileWriteWatcher() as watcher:
        response = client.post("/predict/batch", json=[complete_row, complete_row])

    assert response.status_code == 200
    assert response.json()["count"] == 2
    assert watcher.writes == [], f"batch prediction wrote {watcher.writes}"


def test_prediction_leaves_the_bundle_and_data_untouched(client, complete_row):
    watched = [config.SAVED_MODELS_DIR, config.DATA_RAW_DIR / "uci_ckd.csv"]
    before = [snapshot(path) for path in watched]

    assert client.post("/predict", json=complete_row).status_code == 200
    assert client.post("/predict/batch", json=[complete_row]).status_code == 200

    after = [snapshot(path) for path in watched]
    assert after == before


def test_an_abstention_also_writes_no_file(client):
    empty = {field: None for field in FEATURES}

    with FileWriteWatcher() as watcher:
        response = client.post("/predict", json=empty)

    assert response.status_code == 200
    assert response.json()["status"] == "insufficient_data"
    assert watcher.writes == []


def test_the_request_model_has_no_identifier_field():
    from api.schemas import PatientAssessment

    forbidden = {"name", "mrn", "id", "patient_id", "phone", "address", "dob"}

    assert forbidden.isdisjoint(PatientAssessment.model_fields)


def test_a_row_with_an_identifier_field_is_rejected(client, complete_row):
    payload = dict(complete_row, name="test patient")

    response = client.post("/predict", json=payload)

    assert response.status_code == 422
    assert response.json()["detail"][0]["type"] == "extra_forbidden"
