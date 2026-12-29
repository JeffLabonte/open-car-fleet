"""Safe, reversible web cutover policy and evidence gates."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

CUTOVER_MODES = frozenset({"django", "shadow", "react"})
DJANGO_OWNED_PREFIXES = (
    "/admin/",
    "/attachments/",
    "/auth/",
    "/health/",
    "/i18n/",
    "/login",
    "/logout",
    "/media/",
    "/metrics",
    "/set-test-session",
    "/theme",
)


@dataclass(frozen=True)
class CutoverConfig:
    mode: str = "shadow"
    nginx_config: str = "nginx.conf"

    @classmethod
    def from_env(cls) -> "CutoverConfig":
        mode = os.environ.get("WEB_CUTOVER_MODE", "shadow").strip().lower()
        nginx_config = os.environ.get("WEB_NGINX_CONFIG", "nginx.conf").strip()
        if mode not in CUTOVER_MODES:
            raise ValueError(f"WEB_CUTOVER_MODE must be one of {sorted(CUTOVER_MODES)}")
        if nginx_config not in {"nginx.conf", "nginx.conf.react", "nginx.conf.rollback"}:
            raise ValueError("WEB_NGINX_CONFIG must select a checked-in nginx configuration")
        expected_config = {
            "shadow": "nginx.conf",
            "react": "nginx.conf.react",
            "django": "nginx.conf.rollback",
        }[mode]
        if nginx_config != expected_config:
            raise ValueError("WEB_CUTOVER_MODE and WEB_NGINX_CONFIG must select a matching route")
        return cls(mode=mode, nginx_config=nginx_config)

    def owner_for(self, path: str) -> str:
        """Return the request-serving owner while preserving Django seams."""
        if path.startswith("/api/"):
            return "fastapi"
        if path.startswith(DJANGO_OWNED_PREFIXES):
            return "django"
        if self.mode == "django" or self.nginx_config == "nginx.conf.rollback":
            return "django"
        return "react"


@dataclass(frozen=True)
class CutoverEvidence:
    parity: float
    error_rate: float
    p95_latency_ms: float
    authz: bool
    localization: bool
    media: bool
    backup: bool
    rollback: bool

    @classmethod
    def from_mapping(cls, values: dict[str, Any]) -> "CutoverEvidence":
        return cls(
            parity=float(values["parity"]),
            error_rate=float(values["error_rate"]),
            p95_latency_ms=float(values["p95_latency_ms"]),
            authz=bool(values["authz"]),
            localization=bool(values["localization"]),
            media=bool(values["media"]),
            backup=bool(values["backup"]),
            rollback=bool(values["rollback"]),
        )


GATES = {
    "parity": 0.995,
    "error_rate": 0.01,
    "p95_latency_ms": 1500.0,
}


def confined_path(path: Path, root: Path) -> Path:
    """Resolve a caller-supplied path without allowing directory escape."""
    root = root.expanduser().resolve()
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = root / candidate
    unresolved = candidate.absolute()
    try:
        raw_relative = unresolved.relative_to(root)
    except ValueError as error:
        raise ValueError(f"path must remain under {root}") from error
    candidate = unresolved.resolve()
    try:
        candidate.relative_to(root)
    except ValueError as error:
        raise ValueError(f"path must remain under {root}") from error

    relative = raw_relative
    current = root
    for part in relative.parts:
        current /= part
        if current.is_symlink():
            raise ValueError("symlink paths are not allowed")
    return candidate


def evaluate_gates(evidence: CutoverEvidence) -> dict[str, Any]:
    failures: list[str] = []
    if not 0 <= evidence.parity <= 1 or evidence.parity < GATES["parity"]:
        failures.append("parity")
    if not 0 <= evidence.error_rate <= 1 or evidence.error_rate > GATES["error_rate"]:
        failures.append("error_rate")
    if evidence.p95_latency_ms < 0 or evidence.p95_latency_ms > GATES["p95_latency_ms"]:
        failures.append("p95_latency_ms")
    for name in ("authz", "localization", "media", "backup", "rollback"):
        if not getattr(evidence, name):
            failures.append(name)
    return {"passed": not failures, "failures": failures}


def rollback_triggers(evidence: CutoverEvidence) -> list[str]:
    """Return triggers that require immediate traffic reversal."""
    triggers: list[str] = []
    if evidence.parity < 0.98:
        triggers.append("parity_below_98_percent")
    if evidence.error_rate > 0.02:
        triggers.append("error_rate_above_2_percent")
    if not evidence.authz:
        triggers.append("authorization_regression")
    if not evidence.media:
        triggers.append("media_regression")
    if not evidence.backup or not evidence.rollback:
        triggers.append("rollback_evidence_missing")
    return triggers


def load_evidence(path: Path, root: Path | None = None) -> CutoverEvidence:
    safe_path = confined_path(path, root or Path.cwd())
    if not safe_path.is_file():
        raise ValueError("evidence path must be a regular file")
    with os.fdopen(
        os.open(safe_path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)),
        encoding="utf-8",
    ) as stream:
        return CutoverEvidence.from_mapping(json.load(stream))


def write_private_file(path: Path, content: str) -> None:
    """Create a private metrics file without following a final symlink."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    os.fchmod(descriptor, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(content)
