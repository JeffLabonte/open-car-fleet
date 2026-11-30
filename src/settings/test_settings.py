"""Settings used by the pytest suite.

Extends ``settings.settings`` with two test-only overrides:

* Fast password hashing. Django's default PBKDF2 runs ~1,500,000 iterations,
  which costs seconds per ``create_user`` call and dominates suite runtime.
  No test asserts on hashing behaviour, so tests use MD5.
* A per-process temporary ``MEDIA_ROOT``. Upload tests write real files;
  a unique directory per run (and per xdist worker, via PYTEST_XDIST_WORKER)
  prevents cross-process storage races and keeps the source tree clean.

When ``E2E_DB_PATH`` is set (the ``make test-e2e`` flow), the default database
points at that SQLite file so the pytest process and the live server it drives
through Selenium share the same data.
"""

import atexit
import os
import shutil
import tempfile
from pathlib import Path

from settings.settings import *  # noqa: F401,F403

_e2e_db_path = os.environ.get("E2E_DB_PATH", "").strip()
if _e2e_db_path:
    DATABASES["default"]["NAME"] = _e2e_db_path  # noqa: F405

# Never let the pytest suite or the e2e live server reach the real
# MailerSend API; locmem delivers into django.core.mail.outbox.
MAILERS = {
    "default": {
        "BACKEND": "django.core.mail.backends.locmem.EmailBackend",
    }
}

# Disable django-ratelimit by default in tests so existing suites are not
# throttled. Targeted tests can re-enable it with override_settings.
RATELIMIT_ENABLE = False
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "open-car-fleet-test",
    },
    "ratelimit": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "open-car-fleet-test-ratelimits",
    },
    "dashboard": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "open-car-fleet-test-dashboard",
    },
}

PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]

MEDIA_ROOT = Path(tempfile.mkdtemp(prefix=f"open-car-fleet-media-{os.environ.get('PYTEST_XDIST_WORKER') or 'main'}-"))
atexit.register(shutil.rmtree, MEDIA_ROOT, ignore_errors=True)
