"""Shared helpers for the end-to-end Selenium suites."""

import os
import time
from urllib.parse import urljoin

from selenium import webdriver

from shop.auth import sync_hanko_user


def base_url() -> str:
    """Return the base URL of the running application server."""
    return os.environ.get("E2E_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


def e2e_url(path: str) -> str:
    """Build an absolute URL from a path."""
    return urljoin(base_url(), path)


def ensure_test_user_is_mechanic(email: str, blocker) -> None:
    """Provision the mechanic capability required by fleet-management flows."""
    with blocker.unblock():
        user = sync_hanko_user(
            hanko_id=f"e2e-{email}",
            email=email,
            username=email.split("@")[0],
            provider="local",
        )
        if not user.is_mechanic:
            user.is_mechanic = True
            user.save(update_fields=["is_mechanic"])


def sign_in_with_test_session(
    driver: webdriver.Firefox,
    email: str,
    next_url: str = "/",
    allow_redirect: bool = False,
) -> None:
    """Sign the browser in using the DEBUG-only /set-test-session/ helper.

    The helper uses a same-origin form POST so the email is not exposed in the
    URL query string. Callers should wait for navigation to ``next_url``
    afterwards.
    """
    login_url = e2e_url("/login/")
    target_url = e2e_url(next_url)
    driver.get(login_url)
    driver.execute_script(
        """
        const getCsrfToken = () => {
          const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
          return match ? decodeURIComponent(match[1]) : '';
        };
        const form = document.createElement('form');
        form.method = 'POST';
        form.action = '/set-test-session/';
        const emailInput = document.createElement('input');
        emailInput.type = 'hidden';
        emailInput.name = 'email';
        emailInput.value = arguments[0];
        form.appendChild(emailInput);
        const nextInput = document.createElement('input');
        nextInput.type = 'hidden';
        nextInput.name = 'next';
        nextInput.value = arguments[1];
        form.appendChild(nextInput);
        const csrfInput = document.createElement('input');
        csrfInput.type = 'hidden';
        csrfInput.name = 'csrfmiddlewaretoken';
        csrfInput.value = getCsrfToken();
        form.appendChild(csrfInput);
        document.body.appendChild(form);
        form.submit();
        """,
        email,
        next_url,
    )
    # Wait for the server to set the Django session cookie and complete the
    # redirect. form.submit() returns immediately, so callers must not interact
    # with the browser until the session is established.
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        has_session = any(cookie.get("name") == "sessionid" for cookie in driver.get_cookies())
        if has_session and (driver.current_url == target_url or (allow_redirect and driver.current_url != login_url)):
            return
        time.sleep(0.1)
    raise RuntimeError(f"browser did not reach {target_url} with a session after /set-test-session/")
