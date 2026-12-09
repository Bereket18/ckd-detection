"""Minimal, dependency-free Prometheus metrics for the clinical API.

The API needs five numbers: requests, errors, abstentions, latency, and which
model is loaded. Adding ``prometheus_client`` for that would be a dependency
with its own configuration surface; a small registry with a lock is enough for
a single-process prototype and keeps the exposition format testable.

The metric labels are deliberately bounded: method, **route template** (not the
raw URL), status code, and abstention status. A raw path or a patient value in
a label would turn every request into a new time series and leak input into a
monitoring system.
"""

from __future__ import annotations

import math
import threading
from collections import defaultdict

CONTENT_TYPE_LATEST = "text/plain; version=0.0.4; charset=utf-8"

LATENCY_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def _escape(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace('"', '\\"')
    )


def _labels(**labels: str) -> str:
    if not labels:
        return ""
    rendered = ",".join(f'{key}="{_escape(value)}"' for key, value in sorted(labels.items()))
    return "{" + rendered + "}"


class Metrics:
    """Thread-safe counters, latency buckets and one model-info gauge."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[tuple[str, tuple[tuple[str, str], ...]], float] = defaultdict(float)
        self._latency: dict[tuple[str, str], list[int]] = {}
        self._latency_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._latency_count: dict[tuple[str, str], int] = defaultdict(int)
        self._model_info: dict[str, str] | None = None

    def reset(self) -> None:
        """Drop all series. Tests use it; the running process never does."""
        with self._lock:
            self._counters.clear()
            self._latency.clear()
            self._latency_sum.clear()
            self._latency_count.clear()
            self._model_info = None

    def increment(self, name: str, **labels: str) -> None:
        key = (name, tuple(sorted(labels.items())))
        with self._lock:
            self._counters[key] += 1

    def record_request(self, method: str, route: str, status: int, seconds: float) -> None:
        self.increment(
            "ethiockd_http_requests_total",
            method=method,
            route=route,
            status=str(status),
        )
        if status >= 500:
            self.increment(
                "ethiockd_http_errors_total",
                method=method,
                route=route,
                status=str(status),
            )
        if not math.isfinite(seconds) or seconds < 0:
            seconds = 0.0
        key = (method, route)
        with self._lock:
            buckets = self._latency.setdefault(key, [0] * len(LATENCY_BUCKETS))
            for index, bound in enumerate(LATENCY_BUCKETS):
                if seconds <= bound:
                    buckets[index] += 1
            self._latency_sum[key] += seconds
            self._latency_count[key] += 1

    def record_abstention(self, status: str) -> None:
        self.increment("ethiockd_abstentions_total", status=status)

    def set_model_info(self, version: str, score_kind: str) -> None:
        with self._lock:
            self._model_info = {"version": str(version), "score_kind": str(score_kind)}

    def render(self) -> str:
        lines: list[str] = []
        with self._lock:
            counters = dict(self._counters)
            latency = {key: list(value) for key, value in self._latency.items()}
            latency_sum = dict(self._latency_sum)
            latency_count = dict(self._latency_count)
            model_info = dict(self._model_info) if self._model_info else None

        lines.append("# HELP ethiockd_http_requests_total HTTP requests handled.")
        lines.append("# TYPE ethiockd_http_requests_total counter")
        for (name, labels), value in sorted(counters.items()):
            label_dict = dict(labels)
            if name == "ethiockd_http_requests_total":
                lines.append(f"{name}{_labels(**label_dict)} {value:g}")

        error_series = [
            (labels, value)
            for (name, labels), value in counters.items()
            if name == "ethiockd_http_errors_total"
        ]
        lines.append("# HELP ethiockd_http_errors_total HTTP responses with status >= 500.")
        lines.append("# TYPE ethiockd_http_errors_total counter")
        for labels, value in sorted(error_series):
            lines.append(f"ethiockd_http_errors_total{_labels(**dict(labels))} {value:g}")

        lines.append("# HELP ethiockd_abstentions_total Predictions that abstained, by status.")
        lines.append("# TYPE ethiockd_abstentions_total counter")
        abstentions = [
            (labels, value)
            for (name, labels), value in counters.items()
            if name == "ethiockd_abstentions_total"
        ]
        for labels, value in sorted(abstentions):
            lines.append(f"ethiockd_abstentions_total{_labels(**dict(labels))} {value:g}")

        lines.append(
            "# HELP ethiockd_http_request_duration_seconds Request latency."
        )
        lines.append("# TYPE ethiockd_http_request_duration_seconds histogram")
        for (method, route) in sorted(latency):
            buckets = latency[(method, route)]
            for bound, count in zip(LATENCY_BUCKETS, buckets):
                lines.append(
                    "ethiockd_http_request_duration_seconds_bucket"
                    f"{_labels(method=method, route=route, le=f'{bound:g}')} {count}"
                )
            lines.append(
                "ethiockd_http_request_duration_seconds_bucket"
                f"{_labels(method=method, route=route, le='+Inf')} {latency_count[(method, route)]}"
            )
            lines.append(
                "ethiockd_http_request_duration_seconds_sum"
                f"{_labels(method=method, route=route)} {latency_sum[(method, route)]:g}"
            )
            lines.append(
                "ethiockd_http_request_duration_seconds_count"
                f"{_labels(method=method, route=route)} {latency_count[(method, route)]}"
            )

        if model_info is not None:
            lines.append(
                "# HELP ethiockd_model_info The model currently loaded and how its score is produced."
            )
            lines.append("# TYPE ethiockd_model_info gauge")
            lines.append(f"ethiockd_model_info{_labels(**model_info)} 1")

        return "\n".join(lines) + "\n"


METRICS = Metrics()
