#!/usr/bin/env python3
"""Evaluate recorded parity and operational evidence before web cutover."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from shop.cutover import (  # noqa: E402
    confined_path,
    evaluate_gates,
    load_evidence,
    rollback_triggers,
    write_private_file,
)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--prometheus-output", type=Path)
    parser.add_argument("--evidence-dir", type=Path, default=Path.cwd())
    parser.add_argument(
        "--metrics-dir",
        type=Path,
        default=Path("/var/lib/node_exporter/textfile_collector"),
    )
    args = parser.parse_args()

    try:
        evidence = load_evidence(args.evidence, root=args.evidence_dir)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        print(f"invalid cutover evidence: {error}", file=sys.stderr)
        return 2

    gates = evaluate_gates(evidence)
    triggers = rollback_triggers(evidence)
    result = {"gates": gates, "rollback_triggers": triggers}
    print(json.dumps(result, indent=2, sort_keys=True))

    if args.prometheus_output:
        metrics_path = confined_path(args.prometheus_output, args.metrics_dir)
        metrics_path.parent.mkdir(parents=True, exist_ok=True)
        write_private_file(
            metrics_path,
            "\n".join(
                (
                    "# HELP open_car_fleet_cutover_gate_failed Cutover gate failure state.",
                    "# TYPE open_car_fleet_cutover_gate_failed gauge",
                    f"open_car_fleet_cutover_gate_failed {int(not gates['passed'])}",
                    "# HELP open_car_fleet_cutover_rollback_trigger Rollback trigger state.",
                    "# TYPE open_car_fleet_cutover_rollback_trigger gauge",
                    f"open_car_fleet_cutover_rollback_trigger {int(bool(triggers))}",
                    "",
                )
            ),
        )
    return 0 if gates["passed"] and not triggers else 1


if __name__ == "__main__":
    raise SystemExit(main())
