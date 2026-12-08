"""Versioned contract for hospital -> coordinator federated updates.

The federation in this repository is a *prototype protocol*, not a deployed
service. This module defines what a hospital is allowed to send and what the
coordinator is allowed to release, so both sides fail loudly instead of
silently exchanging something they should not.

The rules that matter:

- **No patient rows, ever.** An update carries model parameters and aggregate
  counts/metrics. Every model forbids unknown fields, so a client cannot smuggle
  an ``age`` column or a free-text note through a "metadata" field.
- **One schema per round.** The first accepted update fixes the model kind,
  feature-schema hash and feature count; later updates must match.
- **Aggregates need a quorum.** Nothing is released until at least
  ``MIN_HOSPITALS`` hospitals have contributed, so a single site's parameters
  are never returned as "the federation".
- **Small cells are suppressed.** Released class counts and metrics are withheld
  when the contributing cells are too small to protect the patients behind
  them. Suppression is explicit — the field is ``null`` with a reason, never
  silently omitted.

What this contract does **not** provide: authentication, transport security,
differential privacy, secure aggregation, or persistence. Hospital IDs are
pseudonyms, not identities, and possession of a pseudonym is not proof of
authorisation. See ``docs/FEDERATED_PROTOCOL.md`` and ADR 0004.
"""

from __future__ import annotations

import hashlib
import math
import re
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


CONTRACT_VERSION = "1.0"
SUPPORTED_CONTRACT_VERSIONS = (CONTRACT_VERSION,)

# A federation of one is not a federation. Three is a provisional engineering
# floor chosen so that releasing an aggregate cannot reveal a single site's
# numbers; it is not a clinical or statistical recommendation.
MIN_HOSPITALS = 3
MAX_HOSPITALS = 50

# Counts below this are suppressed in released aggregates. Ten is a common
# engineering floor for small-cell suppression and, like MIN_HOSPITALS, is
# provisional and must be reviewed before any real deployment.
MIN_REPORT_CELL = 10

MAX_FEATURES = 512
MIN_SCHEMA_FEATURES = 1
MIN_LOCAL_ROWS = 20
MAX_LOCAL_ROWS = 10_000_000

ROUND_ID_PATTERN = r"^[a-z0-9][a-z0-9._-]{0,63}$"
HOSPITAL_ID_PATTERN = r"^h-[0-9a-f]{16}$"
SHA256_PATTERN = r"^[0-9a-f]{64}$"

RoundId = Annotated[str, Field(pattern=ROUND_ID_PATTERN)]
HospitalId = Annotated[str, Field(pattern=HOSPITAL_ID_PATTERN)]
Sha256Hex = Annotated[str, Field(pattern=SHA256_PATTERN)]


class FederatedError(Exception):
    """A rejected operation, with the HTTP status the thin layer should use."""

    def __init__(self, message: str, *, status_code: int = 400, code: str = "invalid"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


class _StrictModel(BaseModel):
    """Every contract object rejects fields the receiving side does not know."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class LocalMetrics(_StrictModel):
    """Aggregate metrics computed on a hospital's own data.

    These are population summaries, never per-patient records. ``n_evaluated``
    lets the coordinator weight the average without assuming the hospital used
    its whole training set as an evaluation set.
    """

    n_evaluated: int = Field(ge=0)
    accuracy: float | None = Field(default=None, ge=0.0, le=1.0)
    sensitivity: float | None = Field(default=None, ge=0.0, le=1.0)
    specificity: float | None = Field(default=None, ge=0.0, le=1.0)
    brier_score: float | None = Field(default=None, ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _no_metrics_without_rows(self) -> "LocalMetrics":
        if self.n_evaluated == 0 and any(
            value is not None
            for value in (
                self.accuracy,
                self.sensitivity,
                self.specificity,
                self.brier_score,
            )
        ):
            raise ValueError("a metric cannot be reported with n_evaluated == 0")
        return self


class HospitalUpdate(_StrictModel):
    """One hospital's contribution to one round.

    The parameter block is deliberately explicit (``coefficients`` and
    ``intercept``) rather than an opaque blob: the contract only covers a
    logistic-regression federation today, and a shape that is named is a shape
    that can be validated.
    """

    contract_version: Literal["1.0"]
    round_id: RoundId
    hospital_id: HospitalId
    model_kind: Literal["logistic_regression"]
    feature_schema_sha256: Sha256Hex
    n_features: int = Field(ge=MIN_SCHEMA_FEATURES, le=MAX_FEATURES)
    coefficients: list[float] = Field(min_length=MIN_SCHEMA_FEATURES, max_length=MAX_FEATURES)
    intercept: float
    n_train_rows: int = Field(ge=MIN_LOCAL_ROWS, le=MAX_LOCAL_ROWS)
    n_positive: int = Field(ge=0)
    n_negative: int = Field(ge=0)
    local_metrics: LocalMetrics | None = None
    submitted_at: datetime

    @field_validator("coefficients")
    @classmethod
    def _coefficients_are_finite(cls, value: list[float]) -> list[float]:
        if not all(math.isfinite(item) for item in value):
            raise ValueError("coefficients must be finite numbers")
        return value

    @field_validator("intercept")
    @classmethod
    def _intercept_is_finite(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("intercept must be a finite number")
        return value

    @field_validator("submitted_at")
    @classmethod
    def _submitted_at_is_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("submitted_at must include a timezone")
        return value

    @model_validator(mode="after")
    def _shape_and_counts_agree(self) -> "HospitalUpdate":
        if len(self.coefficients) != self.n_features:
            raise ValueError(
                f"coefficients has {len(self.coefficients)} entries but "
                f"n_features is {self.n_features}"
            )
        if self.n_positive + self.n_negative != self.n_train_rows:
            raise ValueError(
                "n_positive + n_negative must equal n_train_rows "
                f"({self.n_positive} + {self.n_negative} != {self.n_train_rows})"
            )
        if self.local_metrics is not None:
            if self.local_metrics.n_evaluated > self.n_train_rows:
                raise ValueError(
                    "local_metrics.n_evaluated cannot exceed n_train_rows"
                )
        return self


class AggregateMetrics(_StrictModel):
    """Weighted population metrics released by the coordinator."""

    n_sites: int = Field(ge=0)
    n_evaluated: int = Field(ge=0)
    accuracy: float | None = None
    sensitivity: float | None = None
    specificity: float | None = None
    brier_score: float | None = None


class GlobalModel(_StrictModel):
    """The aggregate a coordinator may release after a round closes."""

    contract_version: Literal["1.0"]
    round_id: RoundId
    model_kind: Literal["logistic_regression"]
    feature_schema_sha256: Sha256Hex
    n_features: int = Field(ge=MIN_SCHEMA_FEATURES, le=MAX_FEATURES)
    coefficients: list[float]
    intercept: float
    hospitals: int = Field(ge=MIN_HOSPITALS)
    total_rows: int = Field(ge=0)
    # Null means suppressed, never zero. ``suppressed`` says why.
    positive_rows: int | None = Field(default=None, ge=0)
    negative_rows: int | None = Field(default=None, ge=0)
    metrics: AggregateMetrics | None = None
    suppressed: list[str] = Field(default_factory=list)
    released_at: datetime


class RoundStatus(_StrictModel):
    """The public state of a round. Hospital IDs are not listed."""

    contract_version: Literal["1.0"]
    round_id: RoundId
    state: Literal["open", "aggregated"]
    hospitals: int = Field(ge=0)
    total_rows: int = Field(ge=0)
    min_hospitals: int = Field(ge=MIN_HOSPITALS)
    model_kind: str | None = None
    n_features: int | None = None
    feature_schema_sha256: str | None = None
    aggregated_at: datetime | None = None


class RoundCreated(_StrictModel):
    contract_version: Literal["1.0"]
    round_id: RoundId
    state: Literal["open"]
    min_hospitals: int = Field(ge=MIN_HOSPITALS)


class RoundCreateRequest(_StrictModel):
    """Only a round ID may be supplied; the quorum is a server-side policy."""

    round_id: RoundId


def pseudonymize(site_name: str, salt: str) -> str:
    """Stable, opaque hospital ID for the contract.

    This is not authentication and not anonymisation: a weak or reused salt
    makes the mapping guessable. Its purpose is to stop a coordinator from
    accumulating a list of hospital *names* while still letting it detect a
    duplicate submission within a round.
    """
    if not site_name or not site_name.strip():
        raise ValueError("site_name must not be empty")
    if not salt:
        raise ValueError("a non-empty salt is required")
    digest = hashlib.sha256(f"{salt}:{site_name}".encode("utf-8")).hexdigest()
    return f"h-{digest[:16]}"


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def weighted_average(values: list[tuple[float, int]]) -> float | None:
    """Weighted mean, or None when there is no usable weight.

    Kept public because the coordinator and tests must agree on the arithmetic;
    an unweighted mean over hospitals of different sizes is a different (and
    wrong) number.
    """
    usable = [(value, weight) for value, weight in values if weight > 0]
    total = sum(weight for _, weight in usable)
    if total == 0:
        return None
    return sum(value * weight for value, weight in usable) / total


def is_valid_round_id(value: str) -> bool:
    return bool(re.fullmatch(ROUND_ID_PATTERN, value))
