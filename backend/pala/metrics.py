"""CloudWatch custom metrics via Embedded Metric Format: one JSON log line, no API calls."""

from __future__ import annotations

import json
import time

NAMESPACE = "PalaAlert"


def emf_line(values: dict[str, float], namespace: str = NAMESPACE, unit: str = "Count") -> str:
    return json.dumps({
        "_aws": {
            "Timestamp": int(time.time() * 1000),
            "CloudWatchMetrics": [{
                "Namespace": namespace,
                "Dimensions": [[]],
                "Metrics": [{"Name": name, "Unit": unit} for name in values],
            }],
        },
        **values,
    })


def emit(**values: float) -> None:
    """Counters: zero values are skipped."""
    values = {k: v for k, v in values.items() if v}
    if values:
        print(emf_line(values))


def emit_value(name: str, value: float | None, unit: str = "None") -> None:
    """A measurement (e.g. hours), emitted even when zero or negative."""
    if value is not None:
        print(emf_line({name: value}, unit=unit))
