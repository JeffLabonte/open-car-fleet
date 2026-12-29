#!/usr/bin/env python3
"""Validate Serve JSON before exposing the application listener through Funnel."""

import json
import sys


def validate_application_funnel(config: dict, hostname: str) -> None:
    listener = f"{hostname}:443"
    if config.get("TCP", {}).get("443") != {"HTTPS": True}:
        raise ValueError("The application must use trusted HTTPS on port 443.")
    handlers = config.get("Web", {}).get(listener, {}).get("Handlers", {})
    if handlers != {"/": {"Proxy": "http://127.0.0.1:8000"}}:
        raise ValueError("Public listener must proxy only the application gateway; separate monitoring first.")
    if config.get("AllowFunnel", {}).get(listener) is not True:
        raise ValueError("Application Funnel is not enabled.")
    if any(enabled and name != listener for name, enabled in config.get("AllowFunnel", {}).items()):
        raise ValueError("Another listener is exposed through Funnel; verify monitoring isolation.")


if __name__ == "__main__":
    try:
        validate_application_funnel(json.load(sys.stdin), sys.argv[1])
    except (ValueError, KeyError, IndexError) as error:
        raise SystemExit(str(error)) from error
    print("Application Funnel configuration passed.")
