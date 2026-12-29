import os
import subprocess
import sys
from pathlib import Path

from scripts.dast_scan import ignore_source_files

ROOT = Path(__file__).resolve().parents[3]


def test_source_copy_excludes_environment_data_and_symlinks(tmp_path):
    for name in (".env", ".env.production", "local.env", "local.env.backup", "db.sqlite3", "app.py"):
        (tmp_path / name).touch()
    (tmp_path / "media").mkdir()
    (tmp_path / "imports").mkdir()
    (tmp_path / "linked.py").symlink_to(tmp_path / "app.py")

    ignored = ignore_source_files(tmp_path, os.listdir(tmp_path))

    assert ignored == {
        ".env",
        ".env.production",
        "local.env",
        "local.env.backup",
        "db.sqlite3",
        "media",
        "imports",
        "linked.py",
    }


def test_missing_zap_fails_with_installation_instructions(tmp_path):
    env = {**os.environ, "ZAP_PATH": str(tmp_path / "missing-zap")}
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/dast_scan.py")],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )

    assert result.returncode != 0
    assert "OWASP ZAP not found" in result.stderr
    assert "ZAP_PATH" in result.stderr
