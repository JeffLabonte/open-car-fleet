#!/usr/bin/env python3
"""Append immutable deployment events and calculate service-scoped DORA metrics."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from statistics import mean
from typing import Any

DEFAULT_LEDGER = Path("/var/lib/open-car-fleet/deployments.jsonl")
PRODUCTION = "production"
EXCLUDED_FLAGS = {"no_op", "ci_retry"}


def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("timestamps must include a timezone")
    return parsed.astimezone(timezone.utc)


def append_event(ledger: Path, values: dict[str, Any]) -> dict[str, Any]:
    ledger.parent.mkdir(parents=True, exist_ok=True)
    event = {
        "schema_version": 1,
        "event_id": values.get("event_id") or str(uuid.uuid4()),
        "deployment_id": values["deployment_id"],
        "event_type": values.get("event_type", "deployment"),
        "phase": values.get("phase", "completed"),
        "service": values["service"],
        "environment": values["environment"],
        "release": values["release"],
        "commit_sha": values["commit_sha"],
        "first_commit_at": values["first_commit_at"],
        "planned": bool(values.get("planned", False)),
        "hotfix": bool(values.get("hotfix", False)),
        "rollback": bool(values.get("rollback", False)),
        "no_op": bool(values.get("no_op", False)),
        "ci_retry": bool(values.get("ci_retry", False)),
        "incident_id": values.get("incident_id"),
        "started_at": values.get("started_at"),
        "live_at": values.get("live_at"),
        "completed_at": values.get("completed_at"),
        "outcome": values.get("outcome"),
        "failure_class": values.get("failure_class"),
        "rollback_reference": values.get("rollback_reference"),
        "rollback_of": values.get("rollback_of") or values.get("rollback_reference"),
        "verification_result": values.get("verification_result"),
        "parent_event_id": values.get("parent_event_id"),
    }
    existing_ids = set()
    if ledger.exists():
        with ledger.open() as stream:
            for line in stream:
                if line.strip():
                    existing_ids.add(json.loads(line)["event_id"])
    if event["event_id"] in existing_ids:
        raise ValueError(f"event_id already exists: {event['event_id']}")
    with ledger.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, sort_keys=True, separators=(",", ":")) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    ledger.chmod(0o600)
    return event


def load_events(ledger: Path) -> list[dict[str, Any]]:
    if not ledger.exists():
        return []
    with ledger.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream if line.strip()]


def build_report(events: list[dict[str, Any]]) -> dict[str, Any]:
    deployments = [
        event
        for event in events
        if event.get("event_type") == "deployment"
        and event.get("phase") == "completed"
        and event.get("environment") == PRODUCTION
        and not any(event.get(flag, False) for flag in EXCLUDED_FLAGS)
    ]
    services = sorted({event["service"] for event in deployments})
    report: dict[str, Any] = {"services": {}}
    for service in services:
        service_deployments = [event for event in deployments if event["service"] == service]
        successful = [event for event in service_deployments if event.get("outcome") == "success"]
        failed = [event for event in service_deployments if event.get("outcome") in {"failed", "failure"}]
        rollbacks = [event for event in events if event.get("rollback") and event.get("service") == service]
        lead_times = [
            (parse_timestamp(event["live_at"]) - parse_timestamp(event["first_commit_at"])).total_seconds()
            for event in successful
            if event.get("live_at") and event.get("first_commit_at")
        ]
        recovery_times = []
        for rollback in rollbacks:
            reference = rollback.get("rollback_reference")
            failed_event = next((event for event in events if event.get("deployment_id") == reference), None)
            if failed_event and failed_event.get("completed_at") and rollback.get("completed_at"):
                recovery_times.append(
                    (
                        parse_timestamp(rollback["completed_at"]) - parse_timestamp(failed_event["completed_at"])
                    ).total_seconds()
                )
        report["services"][service] = {
            "deployment_frequency": len(service_deployments),
            "change_lead_time_seconds_mean": mean(lead_times) if lead_times else None,
            "failed_deployment_recovery_time_seconds_mean": mean(recovery_times) if recovery_times else None,
            "change_fail_rate": len(failed) / len(service_deployments) if service_deployments else 0,
            "deployment_rework_rate": len(rollbacks) / len(service_deployments) if service_deployments else 0,
            "deployment_count": len(service_deployments),
        }
    return report


def report_prometheus(report: dict[str, Any]) -> str:
    lines = [
        "# HELP open_car_fleet_dora_deployment_frequency_total Production deployments.",
        "# TYPE open_car_fleet_dora_deployment_frequency_total gauge",
        "# HELP open_car_fleet_dora_change_lead_time_seconds_mean Mean first-commit-to-live time.",
        "# TYPE open_car_fleet_dora_change_lead_time_seconds_mean gauge",
        "# HELP open_car_fleet_dora_failed_deployment_recovery_time_seconds_mean Mean failed-deployment recovery time.",
        "# TYPE open_car_fleet_dora_failed_deployment_recovery_time_seconds_mean gauge",
        "# HELP open_car_fleet_dora_change_fail_rate Change fail rate.",
        "# TYPE open_car_fleet_dora_change_fail_rate gauge",
        "# HELP open_car_fleet_dora_deployment_rework_rate Deployment rework rate.",
        "# TYPE open_car_fleet_dora_deployment_rework_rate gauge",
    ]
    for service, metrics in report["services"].items():
        label = f'service="{service}",environment="production"'
        lines.extend(
            [
                f"open_car_fleet_dora_deployment_frequency_total{{{label}}} {metrics['deployment_frequency']}",
                f"open_car_fleet_dora_change_lead_time_seconds_mean{{{label}}} {metrics['change_lead_time_seconds_mean'] or 0}",
                f"open_car_fleet_dora_failed_deployment_recovery_time_seconds_mean{{{label}}} {metrics['failed_deployment_recovery_time_seconds_mean'] or 0}",
                f"open_car_fleet_dora_change_fail_rate{{{label}}} {metrics['change_fail_rate']}",
                f"open_car_fleet_dora_deployment_rework_rate{{{label}}} {metrics['deployment_rework_rate']}",
            ]
        )
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ledger", type=Path, default=DEFAULT_LEDGER)
    subparsers = parser.add_subparsers(dest="command", required=True)
    append = subparsers.add_parser("append")
    append.add_argument("--deployment-id", required=True)
    append.add_argument("--service", required=True)
    append.add_argument("--environment", required=True)
    append.add_argument("--release", required=True)
    append.add_argument("--commit-sha", required=True)
    append.add_argument("--first-commit-at", required=True)
    append.add_argument("--phase", choices=("planned", "live", "completed"), default="completed")
    append.add_argument("--event-type", default="deployment")
    append.add_argument("--event-id")
    append.add_argument("--planned", action="store_true")
    append.add_argument("--hotfix", action="store_true")
    append.add_argument("--rollback", action="store_true")
    append.add_argument("--no-op", action="store_true")
    append.add_argument("--ci-retry", action="store_true")
    append.add_argument("--incident-id")
    append.add_argument("--started-at")
    append.add_argument("--live-at")
    append.add_argument("--completed-at")
    append.add_argument("--outcome")
    append.add_argument("--failure-class")
    append.add_argument("--rollback-reference")
    append.add_argument("--rollback-of")
    append.add_argument("--verification-result")
    append.add_argument("--parent-event-id")
    report = subparsers.add_parser("report")
    report.add_argument("--format", choices=("json", "prometheus"), default="json")
    report.add_argument("--output", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "append":
            values = vars(args).copy()
            values.pop("command")
            values.pop("ledger")
            event = append_event(args.ledger, values)
            print(json.dumps(event, sort_keys=True))
            return 0
        output = build_report(load_events(args.ledger))
        rendered = json.dumps(output, indent=2, sort_keys=True) if args.format == "json" else report_prometheus(output)
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            args.output.write_text(rendered, encoding="utf-8")
            args.output.chmod(0o600)
        else:
            print(rendered, end="" if rendered.endswith("\n") else "\n")
        return 0
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"deployment ledger error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
