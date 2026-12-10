"""Render a one-page clinician review packet from a prediction result.

The packet turns a scored assessment into something a clinician can read and
act on inside a supervised pilot. Three rules keep it honest:

* An abstention is presented as an abstention. There is no band, no score and
  no follow-up category when the evidence policy refused to score the row.
* Every dynamic value is escaped, including feature names and driver labels
  that come from model output, not just the patient row.
* Nothing is stored and nothing is fetched: the HTML is a string, with no
  external assets, scripts or fonts, so printing or saving is the clinician's
  explicit action.

Band thresholds are provisional pending clinical sign-off; the packet says so
rather than presenting the category as settled guidance.
"""

from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Any, Mapping

from src.services import privacy

PROTOTYPE_BANNER = (
    "Research screening prototype. Not a diagnosis, not a medical device. "
    "For use only inside a supervised clinical pilot."
)

STATUS_TEXT = {
    "ok": "Scored",
    "low_evidence": "Scored with low evidence (band capped at MODERATE)",
    "insufficient_data": "Not scored: insufficient core evidence",
}

#: Neutral follow-up categories derived from the provisional bands. They name a
#: review path; they are not treatment advice and not a referral rule.
FOLLOW_UP = {
    "HIGH": (
        "Priority clinician review, with confirmatory laboratory assessment. "
        "The band comes from a provisional research threshold."
    ),
    "MODERATE": (
        "Clinician review, with confirmatory laboratory assessment if clinical "
        "context supports it. The band comes from a provisional research threshold."
    ),
    "LOW": (
        "Routine review. Confirmatory testing if symptoms or risk factors are "
        "present. A low band does not exclude kidney disease."
    ),
}

ABSTAINED_FOLLOW_UP = (
    "Not scored. Supply the missing core fields (age, blood pressure, serum "
    "creatinine, haemoglobin, specific gravity, albumin) and repeat the "
    "assessment. No category can be derived from this row."
)

#: These are display labels for the 24 schema fields; they add units and plain
#: names, and they are escaped like any other dynamic value.
FIELD_LABELS = {
    "age": "Age (years)",
    "bp": "Blood pressure (mm Hg)",
    "sg": "Urine specific gravity",
    "al": "Urine albumin (0-5)",
    "su": "Urine sugar (0-5)",
    "bgr": "Blood glucose (mg/dL)",
    "bu": "Blood urea (mg/dL)",
    "sc": "Serum creatinine (mg/dL)",
    "sod": "Sodium (mEq/L)",
    "pot": "Potassium (mEq/L)",
    "hemo": "Haemoglobin (g/dL)",
    "pcv": "Packed cell volume (%)",
    "wc": "White cell count (cells/cmm)",
    "rc": "Red cell count (millions/cmm)",
    "rbc": "Red blood cells",
    "pc": "Pus cells",
    "pcc": "Pus cell clumps",
    "ba": "Bacteria",
    "htn": "Hypertension",
    "dm": "Diabetes mellitus",
    "cad": "Coronary artery disease",
    "appet": "Appetite",
    "pe": "Pedal oedema",
    "ane": "Anaemia",
}

_LIMITATIONS = (
    "Trained on the UCI CKD dataset; no Ethiopian or external validation data exists yet.",
    "Band thresholds are provisional and pending clinical review.",
    "A calibrated probability is not a diagnosis and must not be acted on alone.",
    "This packet is generated in memory and is not stored by the service.",
)

_CSS = """
  :root { font-family: Georgia, 'Times New Roman', serif; }
  body { margin: 2rem auto; max-width: 46rem; color: #111; line-height: 1.45; }
  header h1 { margin: 0.2rem 0; font-size: 1.5rem; }
  .kicker { text-transform: uppercase; letter-spacing: 0.08em; font-size: 0.75rem; color: #555; margin: 0; }
  .banner { border: 1px solid #b00; color: #b00; padding: 0.5rem 0.75rem; font-weight: bold; }
  dl.meta { display: grid; grid-template-columns: 10rem 1fr; gap: 0.15rem 0.75rem; }
  dl.meta dt { font-weight: bold; }
  dl.meta dd { margin: 0; }
  section { margin-top: 1.25rem; border-top: 1px solid #ccc; padding-top: 0.75rem; }
  h2 { font-size: 1.05rem; margin: 0 0 0.4rem; }
  table { border-collapse: collapse; width: 100%; }
  th, td { border: 1px solid #bbb; padding: 0.3rem 0.5rem; text-align: left; font-size: 0.9rem; }
  .band { font-size: 1.3rem; font-weight: bold; }
  .abstained { font-weight: bold; }
  footer { margin-top: 1.5rem; border-top: 1px solid #ccc; padding-top: 0.5rem; font-size: 0.8rem; color: #444; }
  @media print { body { margin: 0; } .noprint { display: none; } }
"""


def _esc(value: Any) -> str:
    return escape(str(value))


def _fmt_value(value: Any) -> str:
    if value is None:
        return "not provided"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _driver_direction(direction: Any) -> str:
    text = str(direction or "")
    return "raises risk" if "raise" in text.lower() else (
        "lowers risk" if "lower" in text.lower() else text
    )


def _meta_rows(result: Mapping[str, Any], generated_at: datetime, request_id: str | None) -> str:
    model = result.get("model") or {}
    rows = [
        ("Generated (UTC)", generated_at.strftime("%Y-%m-%d %H:%M:%S")),
        ("Request", request_id or "not recorded"),
        (
            "Model",
            f"{model.get('name', 'unknown')} · version {model.get('version', 'unknown')}",
        ),
        ("Score type", _score_kind_text(result.get("score_kind"))),
        ("Assessment status", STATUS_TEXT.get(result.get("status"), result.get("status", ""))),
    ]
    return "".join(
        f"<dt>{_esc(label)}</dt><dd>{_esc(value)}</dd>" for label, value in rows
    )


def _score_kind_text(score_kind: Any) -> str:
    if score_kind == "calibrated":
        return "Calibrated probability (candidate; not clinically validated)"
    if score_kind == "uncalibrated":
        return "Raw model score (bundle has no calibrator)"
    return "Not produced (row was not scored)"


def _result_block(result: Mapping[str, Any]) -> str:
    if result.get("status") == "insufficient_data":
        return (
            '<p class="abstained">No band and no score were produced.</p>'
            f"<p>{_esc(result.get('abstention_reason') or 'Insufficient core evidence.')}</p>"
        )
    band = result.get("risk_band")
    score = result.get("ckd_score")
    score_text = (
        f"P(CKD) = {_esc(f'{float(score):.3f}')} "
        "(model score, not a diagnosis; thresholds provisional)"
        if isinstance(score, (int, float))
        else "No score produced"
    )
    return (
        f'<p class="band">Risk band: {_esc(band)}</p>'
        f"<p>{_esc(score_text)}</p>"
        + (
            "<p>The row had little core evidence, so the band is capped at "
            "MODERATE regardless of the score.</p>"
            if result.get("status") == "low_evidence"
            else ""
        )
    )


def _inputs_table(patient: Mapping[str, Any], result: Mapping[str, Any]) -> str:
    imputed = set(result.get("imputed_fields") or [])
    rows = []
    for field, value in patient.items():
        label = FIELD_LABELS.get(field, field)
        state = "imputed" if field in imputed else "provided" if value is not None else "not provided"
        rows.append(
            f"<tr><td>{_esc(label)}</td><td>{_esc(_fmt_value(value))}</td>"
            f"<td>{_esc(state)}</td></tr>"
        )
    return (
        "<table><thead><tr><th>Field</th><th>Value</th><th>Source</th></tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table>"
    )


def _evidence_block(result: Mapping[str, Any], patient: Mapping[str, Any]) -> str:
    evidence = result.get("evidence") or {}
    provided = evidence.get("provided")
    total = evidence.get("total")
    fraction = evidence.get("imputed_fraction")
    summary = "Field coverage was not reported."
    if isinstance(provided, int) and isinstance(total, int):
        summary = f"{provided} of {total} fields were provided by the caller."
        if isinstance(fraction, (int, float)):
            summary += f" {fraction * 100:.0f}% of the features used were imputed."
    missing = evidence.get("required_missing") or []
    if missing:
        summary += " Missing core fields: " + ", ".join(
            FIELD_LABELS.get(field, field) for field in missing
        ) + "."
    return f"<p>{_esc(summary)}</p>{_inputs_table(patient, result)}"


def render_packet(
    result: Mapping[str, Any],
    patient: Mapping[str, Any],
    *,
    request_id: str | None = None,
    generated_at: datetime | None = None,
) -> str:
    """The packet as a standalone HTML string."""
    generated_at = generated_at or datetime.now(timezone.utc)
    drivers = result.get("shap_drivers") or []
    status = result.get("status")
    abstained = status == "insufficient_data"
    follow_up = ABSTAINED_FOLLOW_UP if abstained else FOLLOW_UP.get(
        result.get("risk_band"), ""
    )
    driver_rows = "".join(
        "<tr>"
        f"<td>{_esc(FIELD_LABELS.get(d.get('feature'), d.get('feature')))}</td>"
        f"<td>{_esc(_driver_direction(d.get('direction')))}</td>"
        "</tr>"
        for d in drivers
    )
    drivers_block = (
        f"<table><tbody>{driver_rows}</tbody></table>"
        f"<p>{_esc(result.get('explanation') or '')}</p>"
        if driver_rows
        else "<p>No factor analysis was produced for this row.</p>"
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="robots" content="noindex">
<title>Clinician review packet</title>
<style>{_CSS}</style>
</head>
<body>
<header>
<p class="kicker">EthioCKD-Agent · chronic kidney disease screening</p>
<h1>Clinician review packet</h1>
<p class="banner">{_esc(PROTOTYPE_BANNER)}</p>
</header>
<dl class="meta">{_meta_rows(result, generated_at, request_id)}</dl>
<section><h2>Result</h2>{_result_block(result)}</section>
<section><h2>Evidence</h2>{_evidence_block(result, patient)}</section>
<section><h2>Main factors in this assessment</h2>{drivers_block}</section>
<section><h2>Suggested follow-up category</h2><p>{_esc(follow_up)}</p></section>
<section><h2>Limitations</h2><ul>{''.join(f'<li>{_esc(item)}</li>' for item in _LIMITATIONS)}</ul></section>
<section><h2>Reviewer</h2><p>Name: ______________________ &nbsp; Date: ____________</p>
<p>Reviewer decision and notes are recorded outside this packet.</p></section>
<footer>
<p>{_esc(f'Privacy notice version {privacy.NOTICE_VERSION}, effective {privacy.EFFECTIVE_DATE}.')}
Printed or saved copies are the clinician's record; the service keeps none.</p>
</footer>
</body>
</html>
"""
