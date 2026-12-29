#!/usr/bin/env python3
"""Convert a JUnit report into bounded CI quality metrics."""

import argparse
import xml.etree.ElementTree as ET
from pathlib import Path


def collect(path: Path) -> dict[str, float]:
    root = ET.parse(path).getroot()
    suites = [root] if root.tag == "testsuite" else list(root.iter("testsuite"))
    values = {"tests": 0.0, "failures": 0.0, "skipped": 0.0, "duration": 0.0}
    for suite in suites:
        for key, attribute in (
            ("tests", "tests"),
            ("failures", "failures"),
            ("skipped", "skipped"),
            ("duration", "time"),
        ):
            values[key] += float(suite.attrib.get(attribute, 0))
        values["failures"] += float(suite.attrib.get("errors", 0))
    return values


def write_metrics(values: dict[str, float], workflow: str, output: Path, retries: int, flaky_rate: float) -> None:
    labels = f'workflow="{workflow}"'
    output.write_text(
        "\n".join(
            [
                f"open_car_fleet_ci_tests_total{{{labels}}} {values['tests']:.0f}",
                f"open_car_fleet_ci_failures_total{{{labels}}} {values['failures']:.0f}",
                f"open_car_fleet_ci_skipped_total{{{labels}}} {values['skipped']:.0f}",
                f"open_car_fleet_ci_duration_seconds{{{labels}}} {values['duration']:.3f}",
                f"open_car_fleet_ci_retry_total{{{labels}}} {retries}",
                f"open_car_fleet_ci_flaky_test_rate{{{labels}}} {flaky_rate:.6f}",
                "",
            ]
        )
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--junit", type=Path, required=True)
    parser.add_argument("--workflow", default="test")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--retries", type=int, default=0)
    parser.add_argument("--flaky-rate", type=float, default=0.0)
    args = parser.parse_args()
    if args.retries < 0 or not 0 <= args.flaky_rate <= 1:
        raise SystemExit("retries must be non-negative and flaky rate must be between 0 and 1")
    write_metrics(collect(args.junit), args.workflow, args.output, args.retries, args.flaky_rate)


if __name__ == "__main__":
    main()
