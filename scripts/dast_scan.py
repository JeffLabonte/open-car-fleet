#!/usr/bin/env python3
"""Passively scan a disposable, unauthenticated local Django instance."""

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from wsgiref.simple_server import make_server

ROOT = Path(__file__).resolve().parent.parent


def ignore_source_files(directory, names):
    ignored = set(
        shutil.ignore_patterns(
            ".env*", "*.env", "*.env.*", "*.sqlite3", "*.sqlite3-*", "__pycache__", "media", "staticfiles", "imports"
        )(directory, names)
    )
    ignored.update(name for name in names if (Path(directory) / name).is_symlink())
    return ignored


def main():
    zap = shutil.which(os.environ.get("ZAP_PATH", "zap.sh"))
    if not zap:
        raise SystemExit("OWASP ZAP not found. Install it and set ZAP_PATH to its zap.sh executable.")

    with tempfile.TemporaryDirectory(prefix="open-car-fleet-dast-") as directory:
        temp = Path(directory)
        shutil.copytree(
            ROOT / "src",
            temp / "src",
            ignore=ignore_source_files,
        )
        env = {
            "PATH": os.environ.get("PATH", os.defpath),
            "HOME": str(temp),
            "DEBUG": "True",
            "DJANGO_SECRET_KEY": "dast-only-secret",
            "DJANGO_SETTINGS_MODULE": "settings.test_settings",
            "DJANGO_ALLOWED_HOSTS": "127.0.0.1 localhost",
            "E2E_DB_PATH": str(temp / "db.sqlite3"),
            "HANKO_API_URL": "",
            "POSTGRES_DB": "",
            "SECURE_SSL_REDIRECT": "False",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if os.environ.get("JAVA_HOME"):
            env["JAVA_HOME"] = os.environ["JAVA_HOME"]

        subprocess.run(
            [sys.executable, str(temp / "src/manage.py"), "migrate", "--noinput", "--verbosity", "0"],
            cwd=temp,
            env=env,
            check=True,
        )
        os.environ.clear()
        os.environ.update(env)
        sys.path.insert(0, str(temp / "src"))
        from django.core.wsgi import get_wsgi_application

        with make_server("127.0.0.1", 0, get_wsgi_application()) as server:
            target = f"http://127.0.0.1:{server.server_port}"
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                plan = {
                    "env": {
                        "contexts": [{"name": "local", "urls": [target], "includePaths": [re.escape(target) + "/.*"]}],
                        "parameters": {"failOnError": True, "failOnWarning": True},
                    },
                    "jobs": [
                        {
                            "type": "spider",
                            "parameters": {
                                "context": "local",
                                "url": target,
                                "maxDuration": 1,
                                "postForm": False,
                                "processForm": False,
                            },
                            "tests": [
                                {
                                    "name": "At least one URL discovered",
                                    "type": "stats",
                                    "statistic": "automation.spider.urls.added",
                                    "operator": ">=",
                                    "value": 1,
                                    "onFail": "error",
                                }
                            ],
                        },
                        {"type": "passiveScan-wait", "parameters": {"maxDuration": 1}},
                        {
                            "type": "report",
                            "parameters": {
                                "template": "traditional-json",
                                "reportDir": str(temp),
                                "reportFile": "zap-report.json",
                            },
                        },
                    ],
                }
                plan_path = temp / "zap-plan.json"
                plan_path.write_text(json.dumps(plan))
                with socket.socket() as proxy_socket:
                    proxy_socket.bind(("127.0.0.1", 0))
                    proxy_port = proxy_socket.getsockname()[1]
                subprocess.run(
                    [
                        zap,
                        "-cmd",
                        "-silent",
                        "-host",
                        "127.0.0.1",
                        "-port",
                        str(proxy_port),
                        "-dir",
                        str(temp / "zap"),
                        "-autorun",
                        str(plan_path),
                    ],
                    cwd=temp,
                    env=env,
                    check=True,
                    timeout=300,
                )
                report = json.loads((temp / "zap-report.json").read_text())
                if not report["site"]:
                    raise RuntimeError("ZAP report contains no scanned sites")
                alerts = [alert for site in report["site"] for alert in site["alerts"]]
                print(f"ZAP passive scan: {len(alerts)} alert types", flush=True)
                for alert in alerts:
                    print(f"{alert['riskdesc']}: {alert['alert']} ({alert['count']} instances)", flush=True)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
