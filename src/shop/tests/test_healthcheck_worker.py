from unittest.mock import patch

import pytest
from django.core.management import call_command


@pytest.mark.django_db
def test_worker_healthcheck_verifies_dependencies(capsys):
    call_command("healthcheck_worker")

    assert "worker dependencies ready" in capsys.readouterr().out


@pytest.mark.django_db
def test_worker_healthcheck_fails_when_database_is_unavailable():
    with patch(
        "shop.management.commands.healthcheck_worker.connection.ensure_connection",
        side_effect=ConnectionError("database down"),
    ):
        with pytest.raises(ConnectionError, match="database down"):
            call_command("healthcheck_worker")


@pytest.mark.django_db
def test_worker_healthcheck_fails_when_cache_does_not_round_trip():
    with patch(
        "shop.management.commands.healthcheck_worker.caches",
    ) as caches:
        cache = caches.__getitem__.return_value
        cache.get.return_value = "unexpected"

        with pytest.raises(RuntimeError, match="Redis health check failed"):
            call_command("healthcheck_worker")

        cache.set.assert_called_once_with(
            "open-car-fleet:worker-healthcheck",
            "ok",
            timeout=5,
        )
