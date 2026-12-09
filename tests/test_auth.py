"""Authentication and audit tests.

The dangerous failure is not "no auth configured" -- that is a 503 and easy to
see. It is a route that quietly allows anonymous access, or an audit line that
copies the token or a clinical value into a log. These tests pin both.
"""

import json
import logging
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from api.main import app
from api.observability import ObservabilityMiddleware
from api.security import require_role
from src.services import auth, audit


VIEWER = "v" * 40
CLINICIAN = "c" * 40
ADMIN = "a" * 40


@pytest.fixture
def tokens(monkeypatch):
    mapping = {VIEWER: "viewer", CLINICIAN: "clinician", ADMIN: "admin"}
    monkeypatch.setenv(auth.ENV_VAR, json.dumps(mapping))
    return mapping


@pytest.fixture
def client():
    return TestClient(app)


@pytest.fixture
def admin_app():
    """A tiny app with an admin-only route, so role refusal is testable."""
    mini = FastAPI()
    mini.add_middleware(ObservabilityMiddleware)

    @mini.get("/admin-only")
    def admin_only(principal: auth.Principal = Depends(require_role("admin"))):
        return {"role": principal.role}

    @mini.get("/clinician-only")
    def clinician_only(principal: auth.Principal = Depends(require_role("clinician"))):
        return {"role": principal.role}

    return mini


@pytest.fixture
def audit_records(caplog):
    caplog.set_level(logging.INFO, logger="ethiockd.audit")
    return caplog


def audit_payloads(caplog, request_id=None):
    payloads = [
        json.loads(record.getMessage())
        for record in caplog.records
        if record.name == "ethiockd.audit"
    ]
    if request_id is not None:
        payloads = [p for p in payloads if p.get("request_id") == request_id]
    return payloads


# ---------------------------------------------------------------------------
# Configuration parsing
# ---------------------------------------------------------------------------

def test_absent_configuration_means_auth_is_off(monkeypatch):
    monkeypatch.delenv(auth.ENV_VAR, raising=False)
    assert auth.load_tokens() == {}


def test_a_token_shorter_than_the_minimum_is_refused():
    with pytest.raises(auth.AuthConfigError, match="shorter than"):
        auth.load_tokens(json.dumps({"short": "viewer"}))


def test_an_unknown_role_is_refused():
    with pytest.raises(auth.AuthConfigError, match="unknown role"):
        auth.load_tokens(json.dumps({"x" * 40: "superuser"}))


def test_malformed_json_is_refused():
    with pytest.raises(auth.AuthConfigError, match="not valid JSON"):
        auth.load_tokens("{not json")


def test_a_json_list_is_refused():
    with pytest.raises(auth.AuthConfigError, match="JSON object"):
        auth.load_tokens(json.dumps(["token"]))


def test_a_valid_mapping_loads():
    mapping = {VIEWER: "viewer"}
    assert auth.load_tokens(json.dumps(mapping)) == mapping


# ---------------------------------------------------------------------------
# Header parsing and resolution
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "header, expected",
    [
        (None, None),
        ("", None),
        ("Basic abc", None),
        ("Bearer", None),
        ("Bearer   ", None),
        ("Bearer " + VIEWER, VIEWER),
        ("bearer " + VIEWER, VIEWER),
        ("Bearer  " + VIEWER + "  ", VIEWER),
    ],
)
def test_bearer_parsing(header, expected):
    assert auth.parse_bearer(header) == expected


def test_a_correct_token_resolves_to_its_role(tokens):
    principal = auth.authenticate("Bearer " + CLINICIAN, tokens)

    assert principal is not None
    assert principal.role == "clinician"
    assert principal.token_id == auth.token_id(CLINICIAN)
    assert CLINICIAN not in principal.token_id
    assert len(principal.token_id) == 12


def test_a_wrong_token_resolves_to_nothing(tokens):
    assert auth.authenticate("Bearer " + "z" * 40, tokens) is None


def test_roles_are_hierarchical(tokens):
    admin = auth.authenticate("Bearer " + ADMIN, tokens)
    viewer = auth.authenticate("Bearer " + VIEWER, tokens)

    assert admin.at_least("viewer")
    assert admin.at_least("clinician")
    assert admin.at_least("admin")
    assert viewer.at_least("viewer")
    assert not viewer.at_least("clinician")
    assert not viewer.at_least("admin")


# ---------------------------------------------------------------------------
# The endpoint
# ---------------------------------------------------------------------------

def test_whoami_refuses_to_run_without_configuration(monkeypatch, client):
    monkeypatch.delenv(auth.ENV_VAR, raising=False)

    response = client.get("/auth/whoami")

    assert response.status_code == 503
    assert "CKD_API_TOKENS" in response.json()["detail"]


def test_whoami_requires_a_token(tokens, client):
    response = client.get("/auth/whoami")

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["detail"] == "missing or invalid bearer token"


def test_whoami_rejects_a_wrong_token(tokens, client):
    response = client.get(
        "/auth/whoami", headers={"Authorization": "Bearer " + "z" * 40}
    )

    assert response.status_code == 401


def test_whoami_names_the_role_without_echoing_the_token(tokens, client):
    response = client.get("/auth/whoami", headers={"Authorization": "Bearer " + CLINICIAN})

    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "clinician"
    assert body["authenticated"] is True
    assert body["token_id"] == auth.token_id(CLINICIAN)
    assert CLINICIAN not in response.text


def test_a_viewer_cannot_reach_a_clinician_route(tokens, admin_app):
    response = TestClient(admin_app).get(
        "/clinician-only", headers={"Authorization": "Bearer " + VIEWER}
    )

    assert response.status_code == 403
    assert "viewer" in response.json()["detail"]


def test_a_clinician_can_reach_a_clinician_route(tokens, admin_app):
    response = TestClient(admin_app).get(
        "/clinician-only", headers={"Authorization": "Bearer " + CLINICIAN}
    )

    assert response.status_code == 200
    assert response.json() == {"role": "clinician"}


def test_an_admin_satisfies_a_clinician_route(tokens, admin_app):
    response = TestClient(admin_app).get(
        "/clinician-only", headers={"Authorization": "Bearer " + ADMIN}
    )

    assert response.status_code == 200


def test_a_clinician_does_not_satisfy_an_admin_route(tokens, admin_app):
    response = TestClient(admin_app).get(
        "/admin-only", headers={"Authorization": "Bearer " + CLINICIAN}
    )

    assert response.status_code == 403


# ---------------------------------------------------------------------------
# Audit
# ---------------------------------------------------------------------------

def test_an_allowed_request_is_audited_without_the_token(
    tokens, client, audit_records
):
    response = client.get(
        "/auth/whoami",
        headers={"Authorization": "Bearer " + CLINICIAN, "X-Request-ID": "audit-ok"},
    )

    assert response.status_code == 200
    records = audit_payloads(audit_records, "audit-ok")
    assert [record["event"] for record in records] == ["auth.allowed"]
    record = records[0]
    assert record["actor"] == auth.token_id(CLINICIAN)
    assert record["role"] == "clinician"
    assert record["action"] == "/auth/whoami"
    assert record["outcome"] == "allowed"
    assert CLINICIAN not in json.dumps(records)


def test_a_denied_request_is_audited(tokens, client, audit_records):
    client.get("/auth/whoami", headers={"X-Request-ID": "audit-denied"})

    records = audit_payloads(audit_records, "audit-denied")
    assert [record["event"] for record in records] == ["auth.denied"]
    assert records[0]["actor"] is None
    assert records[0]["outcome"] == "denied"


def test_a_forbidden_request_is_audited_with_the_actor(tokens, admin_app, audit_records):
    TestClient(admin_app).get(
        "/admin-only",
        headers={
            "Authorization": "Bearer " + CLINICIAN,
            "X-Request-ID": "audit-forbidden",
        },
    )

    records = audit_payloads(audit_records, "audit-forbidden")
    assert [record["event"] for record in records] == ["auth.forbidden"]
    assert records[0]["actor"] == auth.token_id(CLINICIAN)
    assert records[0]["outcome"] == "forbidden"


def test_an_unconfigured_route_is_audited(monkeypatch, client, audit_records):
    monkeypatch.delenv(auth.ENV_VAR, raising=False)

    client.get("/auth/whoami", headers={"X-Request-ID": "audit-unconfigured"})

    records = audit_payloads(audit_records, "audit-unconfigured")
    assert [record["event"] for record in records] == ["auth.unconfigured"]


def test_the_access_log_does_not_record_the_authorization_header(
    tokens, client, caplog
):
    caplog.set_level(logging.INFO, logger="ethiockd.access")

    client.get(
        "/auth/whoami",
        headers={"Authorization": "Bearer " + CLINICIAN, "X-Request-ID": "header-check"},
    )

    joined = "\n".join(record.getMessage() for record in caplog.records)
    assert '"route":"/auth/whoami"' in joined
    assert CLINICIAN not in joined
    assert "Bearer" not in joined


def test_audit_and_access_records_stay_separate(tokens, client, caplog):
    caplog.set_level(logging.INFO)
    client.get("/auth/whoami", headers={"Authorization": "Bearer " + VIEWER})

    names = {record.name for record in caplog.records}
    assert "ethiockd.audit" in names
    assert "ethiockd.access" in names
