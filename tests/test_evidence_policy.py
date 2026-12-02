"""Unit tests for the minimum-evidence policy.

These are deliberately independent of the model: the policy's job is to decide
what counts as evidence *before* inference, so its thresholds and boundaries
should be checkable without training anything. The API tests in
``test_api_contract.py`` exercise the same policy end to end.
"""

import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))

import pytest

import config
from src.services.evidence_policy import (
    CORE_PANEL,
    STATUS_INSUFFICIENT,
    STATUS_LOW_EVIDENCE,
    STATUS_OK,
    EvidencePolicy,
)

FEATURES = tuple(config.FEATURE_COLUMNS)
CORE = set(CORE_PANEL)
NON_CORE = tuple(field for field in FEATURES if field not in CORE)


@pytest.fixture
def policy():
    return EvidencePolicy()


def test_empty_row_is_insufficient(policy):
    decision = policy.assess(FEATURES, FEATURES)

    assert decision.status == STATUS_INSUFFICIENT
    assert decision.allows_prediction is False
    assert decision.provided == 0
    assert decision.imputed == len(FEATURES)
    assert decision.missing_fields == FEATURES
    assert "No patient measurements" in decision.abstention_reason


def test_a_single_field_is_still_insufficient(policy):
    """One answer is not a screen, even if the model would happily score it."""
    imputed = [field for field in FEATURES if field != "age"]
    decision = policy.assess(imputed, FEATURES)

    assert decision.status == STATUS_INSUFFICIENT
    assert decision.provided == 1
    assert "bp" in decision.required_missing
    assert "sc" in decision.required_missing
    assert "Required core field(s) missing" in decision.abstention_reason


def test_missing_one_core_field_is_insufficient_even_when_almost_complete(policy):
    """23 of 24 fields present is still not a screen if serum creatinine is gone."""
    decision = policy.assess(["sc"], FEATURES)

    assert decision.status == STATUS_INSUFFICIENT
    assert decision.provided == 23
    assert decision.required_missing == ("sc",)
    assert decision.imputed_fraction < 0.5


def test_core_complete_with_a_few_gaps_is_ok(policy):
    decision = policy.assess(["rbc", "pc", "ba"], FEATURES)

    assert decision.status == STATUS_OK
    assert decision.allows_prediction is True
    assert decision.caps_high_band is False
    assert decision.provided == len(FEATURES) - 3
    assert decision.abstention_reason is None


def test_just_below_half_imputed_is_still_ok(policy):
    imputed = list(NON_CORE[:11])
    decision = policy.assess(imputed, FEATURES)

    assert len(imputed) == 11
    assert decision.imputed_fraction < 0.5
    assert decision.status == STATUS_OK


def test_half_imputed_is_low_evidence_and_caps_the_band(policy):
    imputed = list(NON_CORE[:12])
    decision = policy.assess(imputed, FEATURES)

    assert len(imputed) == 12
    assert decision.imputed_fraction == pytest.approx(0.5)
    assert decision.status == STATUS_LOW_EVIDENCE
    assert decision.allows_prediction is True
    assert decision.caps_high_band is True
    assert "capped at MODERATE" in decision.abstention_reason


def test_more_than_half_imputed_is_low_evidence(policy):
    decision = policy.assess(list(NON_CORE[:16]), FEATURES)

    assert decision.status == STATUS_LOW_EVIDENCE
    assert decision.imputed_fraction > 0.5


def test_evidence_dict_is_json_ready(policy):
    decision = policy.assess(["rbc", "pc"], FEATURES)
    evidence = decision.as_dict()

    assert evidence["provided"] == len(FEATURES) - 2
    assert evidence["imputed"] == 2
    assert evidence["total"] == len(FEATURES)
    assert isinstance(evidence["missing_fields"], list)
    assert isinstance(evidence["required_missing"], list)
    assert 0.0 <= evidence["imputed_fraction"] <= 1.0


def test_unknown_imputed_field_is_rejected(policy):
    with pytest.raises(ValueError, match="not part of the model schema"):
        policy.assess(["not_a_feature"], FEATURES)


def test_model_schema_missing_a_core_field_fails_closed():
    reduced_schema = tuple(field for field in FEATURES if field != "sc")
    decision = EvidencePolicy().assess([], reduced_schema)

    assert decision.status == STATUS_INSUFFICIENT
    assert decision.allows_prediction is False
    assert "sc" in decision.required_missing
    assert "Required core field(s) missing" in decision.abstention_reason


@pytest.mark.parametrize("fraction", [0.0, -0.1, 1.1])
def test_invalid_threshold_is_rejected(fraction):
    with pytest.raises(ValueError, match="max_imputed_fraction"):
        EvidencePolicy(max_imputed_fraction=fraction)


def test_a_custom_threshold_changes_the_boundary():
    strict = EvidencePolicy(max_imputed_fraction=0.25)
    decision = strict.assess(list(NON_CORE[:6]), FEATURES)

    assert decision.imputed_fraction == pytest.approx(0.25)
    assert decision.status == STATUS_LOW_EVIDENCE
