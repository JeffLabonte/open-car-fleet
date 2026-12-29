#!/usr/bin/env python3
"""Export repository-level churn, complexity, duplication, and vulnerability metrics."""

import argparse
import ast
import hashlib
import json
import subprocess
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def churn(repo: Path, days: int) -> Counter[str]:
    result = subprocess.run(
        ["git", "-C", str(repo), "log", f"--since={days} days ago", "--numstat", "--format="],
        check=True,
        capture_output=True,
        text=True,
    )
    values: Counter[str] = Counter()
    for line in result.stdout.splitlines():
        fields = line.split("\t")
        if len(fields) == 3 and fields[0].isdigit() and fields[1].isdigit():
            values[fields[2]] += int(fields[0]) + int(fields[1])
    return values


def complexity(path: Path) -> int:
    try:
        tree = ast.parse(path.read_text())
    except (OSError, SyntaxError, UnicodeDecodeError):
        return 0
    branch_nodes = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try, ast.With, ast.AsyncWith, ast.BoolOp)
    return sum(isinstance(node, branch_nodes) for node in ast.walk(tree))


def duplicate_blocks(repo: Path) -> int:
    blocks: defaultdict[str, int] = defaultdict(int)
    for path in repo.rglob("*"):
        if path.suffix not in {".py", ".js"} or "node_modules" in path.parts or ".git" in path.parts:
            continue
        try:
            lines = [line.strip() for line in path.read_text().splitlines() if line.strip()]
        except (OSError, UnicodeDecodeError):
            continue
        for index in range(len(lines) - 4):
            digest = hashlib.sha256("\n".join(lines[index : index + 5]).encode()).hexdigest()
            blocks[digest] += 1
    return sum(count - 1 for count in blocks.values() if count > 1)


def vulnerability_metrics(path: Path) -> tuple[float, int, int]:
    if not path.exists():
        return 0.0, 0, 0
    mttr: list[float] = []
    escaped = total = 0
    for line in path.read_text().splitlines():
        record = json.loads(line)
        total += 1
        if record.get("escaped"):
            escaped += 1
        if record.get("detected_at") and record.get("fixed_at"):
            start = datetime.fromisoformat(record["detected_at"])
            end = datetime.fromisoformat(record["fixed_at"])
            mttr.append((end - start).total_seconds())
    return (sum(mttr) / len(mttr) if mttr else 0.0), escaped, total


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, default=Path("."))
    parser.add_argument("--since-days", type=int, default=28)
    parser.add_argument("--vulnerability-log", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    changes = churn(args.repo, args.since_days)
    mttr, escaped, vulnerability_total = (
        vulnerability_metrics(args.vulnerability_log) if args.vulnerability_log else (0, 0, 0)
    )
    lines = [
        f'open_car_fleet_code_health_files_changed{{window_days="{args.since_days}"}} {len(changes)}',
        f'open_car_fleet_code_health_churn_lines{{window_days="{args.since_days}"}} {sum(changes.values())}',
        f'open_car_fleet_code_health_duplicate_blocks{{window_days="{args.since_days}"}} {duplicate_blocks(args.repo)}',
        f"open_car_fleet_vulnerability_mttr_seconds {mttr:.3f}",
        f"open_car_fleet_vulnerability_escape_rate {escaped / vulnerability_total if vulnerability_total else 0:.6f}",
        f"open_car_fleet_vulnerability_records_total {vulnerability_total}",
    ]
    for path, lines_changed in changes.most_common(50):
        source = args.repo / path
        lines.append(f'open_car_fleet_code_health_file_churn{{path="{path.replace(chr(34), "")}"}} {lines_changed}')
        if source.suffix == ".py":
            lines.append(f'open_car_fleet_code_health_complexity{{path="{path}"}} {complexity(source)}')
    args.output.write_text("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
