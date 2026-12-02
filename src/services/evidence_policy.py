"""Minimum-evidence policy for CKD screening.

The model imputes every missing feature from the training population. That is
reasonable for a laboratory dataset, but at the point of care an imputed value
is not a measurement. This policy decides, *before the model is called*,
whether a row contains enough patient-supplied evidence to justify a screening
signal at all.

The thresholds below are a **provisional engineering default**, not a clinical
consensus. They are deliberately conservative, and they must be reviewed and
signed off by a clinician before any deployment. The decision record is
``docs/adr/0001-evidence-policy.md``.

Three outcomes:

``ok``
    The core panel is present and imputation is below the cap. A normal result.

``low_evidence``
    The core panel is present but at least half of the features were imputed.
    The row may still be scored, but a HIGH band is capped at MODERATE and the
    response says why. A HIGH band from a mostly-imputed row is the exact
    failure this policy exists to prevent.

``insufficient_data``
    The row cannot support a screen at all: either nothing was supplied, or a
    required core field is missing. No model call, no prediction, no band.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

STATUS_OK = "ok"
STATUS_LOW_EVIDENCE = "low_evidence"
STATUS_INSUFFICIENT = "insufficient_data"

# Features a CKD screen cannot honestly do without. Age and blood pressure are
# demographics/vitals; sc, hemo, sg and al are the renal panel the model leans
# on most (serum creatinine, hemoglobin, urine specific gravity, albuminuria).
# Missing any one of these means the row is not a screen -- it is a form.
CORE_PANEL: tuple[str, ...] = ("age", "bp", "sc", "hemo", "sg", "al")

# At or above this fraction of imputed features the row describes the training
# population more than the patient. 0.5 is deliberately conservative: half a
# screen is not a screen. Change it only with clinical review.
MAX_IMPUTED_FRACTION = 0.5


@dataclass(frozen=True)
class EvidenceDecision:
    """The policy's verdict for one row, before any model call."""

    status: str
    total: int
    provided: int
    imputed: int
    missing_fields: tuple[str, ...]
    required_missing: tuple[str, ...]
    abstention_reason: str | None

    @property
    def imputed_fraction(self) -> float:
        return self.imputed / self.total if self.total else 0.0

    @property
    def allows_prediction(self) -> bool:
        return self.status != STATUS_INSUFFICIENT

    @property
    def caps_high_band(self) -> bool:
        return self.status == STATUS_LOW_EVIDENCE

    def as_dict(self) -> dict:
        """JSON-ready evidence summary, stable across the API and the CLI."""
        return {
            "provided": self.provided,
            "imputed": self.imputed,
            "total": self.total,
            "imputed_fraction": round(self.imputed_fraction, 4),
            "missing_fields": list(self.missing_fields),
            "required_missing": list(self.required_missing),
        }


class EvidencePolicy:
    """Decide whether a row has enough evidence for a screening result."""

    def __init__(
        self,
        core_panel: Sequence[str] = CORE_PANEL,
        max_imputed_fraction: float = MAX_IMPUTED_FRACTION,
    ):
        if not 0.0 < max_imputed_fraction <= 1.0:
            raise ValueError(
                "max_imputed_fraction must be in (0, 1]; got "
                f"{max_imputed_fraction!r}."
            )
        self.core_panel = tuple(core_panel)
        self.max_imputed_fraction = float(max_imputed_fraction)

    def assess(
        self,
        imputed_fields: Iterable[str],
        feature_columns: Sequence[str],
    ) -> EvidenceDecision:
        """Return the decision for one row.

        ``imputed_fields`` must name the features whose value had no usable
        patient-supplied cell. ``feature_columns`` is the model's exact schema,
        in order, so the denominator and the missing list are the same ones the
        model would see.
        """
        features = tuple(feature_columns)
        imputed = set(imputed_fields)

        unknown = imputed.difference(features)
        if unknown:
            raise ValueError(
                "Evidence policy received field(s) that are not part of the "
                f"model schema: {sorted(unknown)}."
            )
        unknown_core = set(self.core_panel).difference(features)

        total = len(features)
        missing_fields = tuple(field for field in features if field in imputed)
        # If this model was trained on a reduced feature intersection that does
        # not include the full core panel, it can never satisfy this policy.
        # Fail closed at prediction time and name the unsupported core fields;
        # do not turn a configuration mismatch into a startup crash or a score.
        required_missing = tuple(
            field for field in self.core_panel
            if field in imputed or field in unknown_core
        )
        provided = total - len(missing_fields)

        if provided == 0:
            return EvidenceDecision(
                status=STATUS_INSUFFICIENT,
                total=total,
                provided=0,
                imputed=total,
                missing_fields=missing_fields,
                required_missing=required_missing,
                abstention_reason=(
                    "No patient measurements were supplied. A CKD screen cannot "
                    "be produced from imputed values alone."
                ),
            )

        if required_missing:
            return EvidenceDecision(
                status=STATUS_INSUFFICIENT,
                total=total,
                provided=provided,
                imputed=len(missing_fields),
                missing_fields=missing_fields,
                required_missing=required_missing,
                abstention_reason=(
                    "Required core field(s) missing: "
                    + ", ".join(required_missing)
                    + ". A CKD screen cannot be produced without them."
                ),
            )

        fraction = len(missing_fields) / total if total else 0.0
        if fraction >= self.max_imputed_fraction:
            return EvidenceDecision(
                status=STATUS_LOW_EVIDENCE,
                total=total,
                provided=provided,
                imputed=len(missing_fields),
                missing_fields=missing_fields,
                required_missing=(),
                abstention_reason=(
                    f"{len(missing_fields)} of {total} fields were imputed "
                    f"({fraction:.0%}). A HIGH band is capped at MODERATE for "
                    "this row; do not read it as a confident high-risk screen."
                ),
            )

        return EvidenceDecision(
            status=STATUS_OK,
            total=total,
            provided=provided,
            imputed=len(missing_fields),
            missing_fields=missing_fields,
            required_missing=(),
            abstention_reason=None,
        )


def cap_risk_band(band: str, decision: EvidenceDecision) -> str:
    """Apply the low-evidence cap to a band.

    Single definition shared by the HTTP service, the batch CLI and the
    interactive agent. A HIGH band from a mostly-imputed row is the failure the
    policy exists to prevent; every caller must cap it the same way.
    """
    if decision.caps_high_band and band == "HIGH":
        return "MODERATE"
    return band
