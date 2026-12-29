#!/usr/bin/env python3
"""Export service-scoped incident lifecycle and recurrence metrics from JSONL."""

import argparse
import json
from datetime import datetime
from pathlib import Path
from statistics import mean


def timestamp(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if value else None


def seconds(start: str | None, end: str | None) -> float | None:
    first, last = timestamp(start), timestamp(end)
    return (last - first).total_seconds() if first and last else None


def render(records: list[dict[str, object]]) -> str:
    by_service: dict[str, list[dict[str, object]]] = {}
    for record in records:
        service = str(record.get("service", "unknown"))
        by_service.setdefault(service, []).append(record)
    lines = [
        "# HELP open_car_fleet_incidents_total Recorded incidents.",
        "# TYPE open_car_fleet_incidents_total gauge",
    ]
    for service, incidents in sorted(by_service.items()):
        label = f'service="{service}"'
        mttd = [
            value
            for incident in incidents
            if (value := seconds(incident.get("started_at"), incident.get("detected_at")))
        ]
        mttr = [
            value
            for incident in incidents
            if (value := seconds(incident.get("detected_at"), incident.get("recovered_at")))
        ]
        acknowledgement = [
            value
            for incident in incidents
            if (value := seconds(incident.get("detected_at"), incident.get("acknowledged_at")))
        ]
        recurrence = sum(bool(incident.get("recurrence_of")) for incident in incidents) / len(incidents)
        error_budget = sum(float(incident.get("error_budget_impact_seconds", 0)) for incident in incidents)
        lines.extend(
            [
                f"open_car_fleet_incidents_total{{{label}}} {len(incidents)}",
                f"open_car_fleet_incident_mttd_seconds{{{label}}} {mean(mttd) if mttd else 0}",
                f"open_car_fleet_incident_mttr_seconds{{{label}}} {mean(mttr) if mttr else 0}",
                f"open_car_fleet_incident_acknowledgement_seconds{{{label}}} {mean(acknowledgement) if acknowledgement else 0}",
                f"open_car_fleet_incident_recurrence_rate{{{label}}} {recurrence}",
                f"open_car_fleet_incident_error_budget_impact_seconds{{{label}}} {error_budget}",
            ]
        )
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    records = [json.loads(line) for line in args.input.read_text().splitlines() if line.strip()]
    args.output.write_text(render(records))


if __name__ == "__main__":
    main()
