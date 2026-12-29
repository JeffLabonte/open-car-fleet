import copy
import importlib.util
from pathlib import Path

import pytest

script = Path(__file__).resolve().parents[3] / "scripts" / "check-application-funnel.py"
spec = importlib.util.spec_from_file_location("check_application_funnel", script)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


@pytest.fixture
def funnel_config():
    return {
        "TCP": {"443": {"HTTPS": True}},
        "Web": {"fleet.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:8000"}}}},
        "AllowFunnel": {"fleet.example.ts.net:443": True},
    }


def test_public_application_can_coexist_with_private_monitoring(funnel_config):
    funnel_config["TCP"]["8443"] = {"HTTPS": True}
    funnel_config["Web"]["fleet.example.ts.net:8443"] = {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3001"}}}
    module.validate_application_funnel(funnel_config, "fleet.example.ts.net")


def test_monitoring_path_on_public_listener_is_rejected(funnel_config):
    funnel_config["Web"]["fleet.example.ts.net:443"]["Handlers"]["/grafana"] = {"Proxy": "http://127.0.0.1:3001"}
    with pytest.raises(ValueError, match="separate monitoring"):
        module.validate_application_funnel(funnel_config, "fleet.example.ts.net")


def test_other_public_listener_is_rejected(funnel_config):
    funnel_config["AllowFunnel"]["fleet.example.ts.net:8443"] = True
    with pytest.raises(ValueError, match="Another listener"):
        module.validate_application_funnel(funnel_config, "fleet.example.ts.net")


def test_wrong_gateway_and_disabled_tls_or_funnel_are_rejected(funnel_config):
    for key, value in (
        ("TCP", {"443": {"HTTPS": False}}),
        ("AllowFunnel", {}),
        ("Web", {"fleet.example.ts.net:443": {"Handlers": {"/": {"Proxy": "http://127.0.0.1:3001"}}}}),
    ):
        invalid = copy.deepcopy(funnel_config)
        invalid[key] = value
        with pytest.raises(ValueError):
            module.validate_application_funnel(invalid, "fleet.example.ts.net")
