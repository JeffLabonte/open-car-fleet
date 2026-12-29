#!/usr/bin/env python3
"""Validate public documentation freshness, links, and sensitive content."""

from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
from pathlib import Path
from urllib.parse import unquote

REVIEW_MARKER = re.compile(r"<!--\s*docs-review:\s*(\d{4}-\d{2}-\d{2})\s*-->")
MARKDOWN_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+['\"][^'\"]*['\"])?\)")
PRIVATE_HOSTNAME = re.compile(r"\b[\w-]+(?:\.[\w-]+)*\.ts\.net\b", re.IGNORECASE)
PRIVATE_VALUE = re.compile(r"(?:DJANGO_SECRET_KEY|MAILERSEND_API_TOKEN)\s*=\s*(?!<|your-|ci-only-)[^\s`]+")
PRIVATE_KEY = re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")


def documentation_files(root: Path) -> list[Path]:
    return sorted([root / "README.md", *root.glob("docs/**/*.md")])


def check_review_date(path: Path, today: dt.date, max_age: int) -> list[str]:
    match = REVIEW_MARKER.search(path.read_text(encoding="utf-8"))
    if not match:
        return [f"{path}: missing <!-- docs-review: YYYY-MM-DD --> marker"]

    try:
        reviewed = dt.date.fromisoformat(match.group(1))
    except ValueError:
        return [f"{path}: invalid docs-review date {match.group(1)!r}"]

    age = (today - reviewed).days
    if age > max_age:
        return [f"{path}: last reviewed {reviewed.isoformat()} ({age} days ago)"]
    if reviewed > today:
        return [f"{path}: docs-review date {reviewed.isoformat()} is in the future"]
    return []


def check_sensitive_content(path: Path, text: str) -> list[str]:
    findings: list[str] = []
    for pattern, message in (
        (PRIVATE_HOSTNAME, "private Tailscale hostname"),
        (PRIVATE_VALUE, "secret-like environment value"),
        (PRIVATE_KEY, "private key material"),
    ):
        if pattern.search(text):
            findings.append(f"{path}: contains {message}")
    return findings


def check_local_links(root: Path, path: Path, text: str) -> list[str]:
    findings: list[str] = []
    for raw_target in MARKDOWN_LINK.findall(text):
        target = unquote(raw_target.strip("<>"))
        if not target or target.startswith(("#", "http://", "https://", "mailto:", "tel:")):
            continue
        target = target.split("#", 1)[0].split("?", 1)[0]
        if not target:
            continue
        resolved = (path.parent / target).resolve()
        if not resolved.exists():
            findings.append(f"{path}: broken local link {raw_target!r}")
            continue
        if resolved.is_dir() and not (resolved / "index.md").exists():
            findings.append(f"{path}: local link does not target a document {raw_target!r}")
    return findings


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--max-age", type=int, default=180)
    args = parser.parse_args()

    today = dt.date.today()
    findings: list[str] = []
    for path in documentation_files(args.root):
        text = path.read_text(encoding="utf-8")
        findings.extend(check_review_date(path, today, args.max_age))
        findings.extend(check_sensitive_content(path, text))
        findings.extend(check_local_links(args.root, path, text))

    if findings:
        print("\n".join(findings), file=sys.stderr)
        return 1

    print(
        f"Validated {len(documentation_files(args.root))} public documentation files "
        f"(review age <= {args.max_age} days, local links, sensitive-content scan)."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
