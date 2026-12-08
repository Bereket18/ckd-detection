"""In-memory coordinator for the federated prototype.

The coordinator accepts model updates and aggregate reports, and releases a
weighted global model only after a quorum of hospitals has contributed. It
stores state in process memory: restarting it forgets every round. That is
deliberate for the prototype (there is no database and no patient data to
protect at rest), but it means a failed process loses an open round, and it
must not be presented as a durable service.

There is **no authentication**. Every endpoint is reachable by anyone who can
reach the port. Run it on loopback, behind a trusted network boundary, or not
at all; see ``docs/FEDERATED_PROTOCOL.md``.

The HTTP layer is a thin adapter over :class:`Coordinator`, which is where the
rules live. Tests exercise both, so a rule cannot be lost by changing only the
routes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from fastapi import FastAPI, HTTPException

from src.federated import contract
from src.federated.contract import (
    CONTRACT_VERSION,
    MIN_HOSPITALS,
    MIN_REPORT_CELL,
    AggregateMetrics,
    FederatedError,
    GlobalModel,
    HospitalUpdate,
    RoundCreateRequest,
    RoundCreated,
    RoundId,
    RoundStatus,
    weighted_average,
)


@dataclass
class _Round:
    round_id: str
    min_hospitals: int
    updates: dict[str, HospitalUpdate] = field(default_factory=dict)
    state: Literal["open", "aggregated"] = "open"
    model: GlobalModel | None = None
    aggregated_at: datetime | None = None


class Coordinator:
    """The federation rules, independent of HTTP."""

    def __init__(
        self,
        *,
        min_hospitals: int = MIN_HOSPITALS,
        min_report_cell: int = MIN_REPORT_CELL,
        max_hospitals: int = contract.MAX_HOSPITALS,
    ):
        if min_hospitals < MIN_HOSPITALS:
            raise ValueError(
                f"min_hospitals cannot be below {MIN_HOSPITALS}; a smaller "
                "quorum would release a single site's contribution"
            )
        if min_report_cell < 1:
            raise ValueError("min_report_cell must be at least 1")
        if max_hospitals < min_hospitals:
            raise ValueError("max_hospitals cannot be below min_hospitals")
        self.min_hospitals = min_hospitals
        self.min_report_cell = min_report_cell
        self.max_hospitals = max_hospitals
        self._rounds: dict[str, _Round] = {}

    # -- round lifecycle -------------------------------------------------
    def create_round(self, round_id: str) -> RoundCreated:
        if not contract.is_valid_round_id(round_id):
            raise FederatedError(
                f"invalid round_id {round_id!r}", status_code=422, code="invalid_round_id"
            )
        if round_id in self._rounds:
            raise FederatedError(
                f"round {round_id!r} already exists", status_code=409, code="round_exists"
            )
        self._rounds[round_id] = _Round(round_id, self.min_hospitals)
        return RoundCreated(
            contract_version=CONTRACT_VERSION,
            round_id=round_id,
            state="open",
            min_hospitals=self.min_hospitals,
        )

    def _round(self, round_id: str) -> _Round:
        try:
            return self._rounds[round_id]
        except KeyError:
            raise FederatedError(
                f"unknown round {round_id!r}", status_code=404, code="unknown_round"
            ) from None

    def submit(self, update: HospitalUpdate) -> RoundStatus:
        if update.contract_version not in contract.SUPPORTED_CONTRACT_VERSIONS:
            raise FederatedError(
                f"unsupported contract_version {update.contract_version!r}",
                status_code=422,
                code="unsupported_contract",
            )
        round_ = self._round(update.round_id)
        if round_.state != "open":
            raise FederatedError(
                f"round {update.round_id!r} is already aggregated; start a new round",
                status_code=409,
                code="round_closed",
            )
        if update.hospital_id in round_.updates:
            raise FederatedError(
                f"hospital {update.hospital_id!r} already submitted to this round",
                status_code=409,
                code="duplicate_hospital",
            )
        if len(round_.updates) >= self.max_hospitals:
            raise FederatedError(
                f"round {update.round_id!r} already has {self.max_hospitals} hospitals",
                status_code=409,
                code="round_full",
            )

        first = next(iter(round_.updates.values()), None)
        if first is not None:
            mismatches = []
            if update.model_kind != first.model_kind:
                mismatches.append("model_kind")
            if update.feature_schema_sha256 != first.feature_schema_sha256:
                mismatches.append("feature_schema_sha256")
            if update.n_features != first.n_features:
                mismatches.append("n_features")
            if mismatches:
                raise FederatedError(
                    "update does not match the round's accepted schema: "
                    + ", ".join(mismatches),
                    status_code=409,
                    code="schema_mismatch",
                )

        round_.updates[update.hospital_id] = update
        return self._status(round_)

    def _status(self, round_: _Round) -> RoundStatus:
        first = next(iter(round_.updates.values()), None)
        return RoundStatus(
            contract_version=CONTRACT_VERSION,
            round_id=round_.round_id,
            state=round_.state,
            hospitals=len(round_.updates),
            total_rows=sum(update.n_train_rows for update in round_.updates.values()),
            min_hospitals=round_.min_hospitals,
            model_kind=first.model_kind if first else None,
            n_features=first.n_features if first else None,
            feature_schema_sha256=first.feature_schema_sha256 if first else None,
            aggregated_at=round_.aggregated_at,
        )

    def status(self, round_id: str) -> RoundStatus:
        return self._status(self._round(round_id))

    # -- aggregation -----------------------------------------------------
    def aggregate(self, round_id: str) -> GlobalModel:
        round_ = self._round(round_id)
        if round_.state == "aggregated":
            if round_.model is None:  # pragma: no cover - internal invariant
                raise RuntimeError("round is aggregated without a model")
            return round_.model

        updates = list(round_.updates.values())
        if len(updates) < round_.min_hospitals:
            raise FederatedError(
                f"quorum not met: {len(updates)} of {round_.min_hospitals} hospitals "
                "have submitted; no aggregate can be released",
                status_code=409,
                code="quorum_not_met",
            )

        n_features = updates[0].n_features
        coefficients = [
            weighted_average(
                [(update.coefficients[index], update.n_train_rows) for update in updates]
            )
            for index in range(n_features)
        ]
        if any(value is None for value in coefficients):  # pragma: no cover
            raise RuntimeError("weighted average produced no value with positive weights")

        intercept = weighted_average(
            [(update.intercept, update.n_train_rows) for update in updates]
        )
        total_rows = sum(update.n_train_rows for update in updates)
        positive_rows = sum(update.n_positive for update in updates)
        negative_rows = sum(update.n_negative for update in updates)

        suppressed: list[str] = []
        released_positive: int | None = positive_rows
        released_negative: int | None = negative_rows
        if positive_rows < self.min_report_cell or negative_rows < self.min_report_cell:
            released_positive = None
            released_negative = None
            suppressed.append("class_counts")

        metrics = self._aggregate_metrics(updates, suppressed)

        model = GlobalModel(
            contract_version=CONTRACT_VERSION,
            round_id=round_.round_id,
            model_kind=updates[0].model_kind,
            feature_schema_sha256=updates[0].feature_schema_sha256,
            n_features=n_features,
            coefficients=[float(value) for value in coefficients],
            intercept=float(intercept),
            hospitals=len(updates),
            total_rows=total_rows,
            positive_rows=released_positive,
            negative_rows=released_negative,
            metrics=metrics,
            suppressed=suppressed,
            released_at=contract.utc_now(),
        )
        round_.state = "aggregated"
        round_.model = model
        round_.aggregated_at = model.released_at
        return model

    def _aggregate_metrics(
        self, updates: list[HospitalUpdate], suppressed: list[str]
    ) -> AggregateMetrics | None:
        reporting = [
            (update, update.local_metrics)
            for update in updates
            if update.local_metrics is not None
            and update.local_metrics.n_evaluated > 0
        ]
        if len(reporting) < self.min_hospitals:
            suppressed.append("local_metrics")
            return None

        total_evaluated = sum(metrics.n_evaluated for _, metrics in reporting)
        if total_evaluated < self.min_report_cell:
            suppressed.append("local_metrics")
            return None

        def average(field_name: str) -> float | None:
            values = []
            for _, metrics in reporting:
                value = getattr(metrics, field_name)
                if value is not None:
                    values.append((value, metrics.n_evaluated))
            return weighted_average(values)

        return AggregateMetrics(
            n_sites=len(reporting),
            n_evaluated=total_evaluated,
            accuracy=average("accuracy"),
            sensitivity=average("sensitivity"),
            specificity=average("specificity"),
            brier_score=average("brier_score"),
        )

    def get_model(self, round_id: str) -> GlobalModel:
        round_ = self._round(round_id)
        if round_.state != "aggregated" or round_.model is None:
            raise FederatedError(
                f"round {round_id!r} has no released aggregate yet",
                status_code=409,
                code="not_aggregated",
            )
        return round_.model


def _http_error(exc: FederatedError) -> HTTPException:
    return HTTPException(
        status_code=exc.status_code,
        detail={"code": exc.code, "message": exc.message},
    )


def create_app(coordinator: Coordinator | None = None) -> FastAPI:
    """Build the coordinator's HTTP surface.

    A fresh app is created per call so tests can use an isolated coordinator;
    the module-level ``app`` is what uvicorn serves.
    """
    coordinator = coordinator or Coordinator()
    app = FastAPI(
        title="EthioCKD Federated Coordinator",
        version=CONTRACT_VERSION,
        description=(
            "Prototype coordinator: accepts aggregate model updates and releases "
            "a weighted global model after quorum. No authentication, no "
            "persistence, no patient data."
        ),
    )

    @app.get("/federated/health")
    def health() -> dict:
        return {
            "status": "ok",
            "contract_version": CONTRACT_VERSION,
            "min_hospitals": coordinator.min_hospitals,
            "authenticated": False,
            "persistent": False,
        }

    @app.post("/federated/rounds", status_code=201, response_model=RoundCreated)
    def create_round(payload: RoundCreateRequest) -> RoundCreated:
        try:
            return coordinator.create_round(payload.round_id)
        except FederatedError as exc:
            raise _http_error(exc) from None

    @app.get(
        "/federated/rounds/{round_id}", response_model=RoundStatus
    )
    def round_status(round_id: RoundId) -> RoundStatus:
        try:
            return coordinator.status(round_id)
        except FederatedError as exc:
            raise _http_error(exc) from None

    @app.post(
        "/federated/rounds/{round_id}/updates", response_model=RoundStatus
    )
    def submit_update(round_id: RoundId, update: HospitalUpdate) -> RoundStatus:
        # The path is authoritative. A body that names a different round is a
        # client bug, not a second update target.
        if update.round_id != round_id:
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "round_id_mismatch",
                    "message": "body round_id does not match the URL",
                },
            )
        try:
            return coordinator.submit(update)
        except FederatedError as exc:
            raise _http_error(exc) from None

    @app.post(
        "/federated/rounds/{round_id}/aggregate", response_model=GlobalModel
    )
    def aggregate(round_id: RoundId) -> GlobalModel:
        try:
            return coordinator.aggregate(round_id)
        except FederatedError as exc:
            raise _http_error(exc) from None

    @app.get(
        "/federated/rounds/{round_id}/model", response_model=GlobalModel
    )
    def global_model(round_id: RoundId) -> GlobalModel:
        try:
            return coordinator.get_model(round_id)
        except FederatedError as exc:
            raise _http_error(exc) from None

    return app


app = create_app()
