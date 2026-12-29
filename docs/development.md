<!-- docs-review: 2026-12-29 -->

# Development guide

Local development workflow, database lifecycle, and test suites.

## Prerequisites

You need Python >= 3.12, Poetry, and a container runtime (Docker with the Compose plugin) to run the full stack.

Install them automatically with:

```bash
make install-prereqs
```

The initial React web shell has an independent local workflow:

```bash
npm ci
npm run web:dev
npm run web:build
```

`npm run check` includes the React production build. The generated
`web/dist/` directory is a build artifact and is not committed. The shell is
not the production traffic path yet. The dashboard, fleet, and car pages use
the versioned FastAPI resources while Django routes remain available for
rollback. See the
[React web shell architecture note](architecture/react-web-shell.md) for the
incremental migration boundary.

The car page also exercises the maintenance migration slice: work jobs,
reports, inspections (including draft autosave/finalization), unified staged
attachments, and car documents use `/api/v1`. Run the focused checks when
changing this surface:

```bash
poetry run pytest -q src/api/tests/test_api.py
npm run check
```

The complete transitional stack can also be run with Compose:

```bash
make compose-config  # validate the resolved service graph
make compose-up      # Postgres, Redis, React delivery, API, Django, and worker
make compose-logs SERVICE=api
make compose-down
```

The React delivery service is a static nginx container. It proxies `/api/` to
FastAPI and legacy login, media, and static paths to the transitional Django
service. Production keeps Django available as the rollback path; no traffic
cutover is implied by this stack.

The auth/profile migration slice uses the same commands. API tests cover
Hanko identity binding, cookie CSRF enforcement, profile/onboarding validation,
fleet role checks, invitation email matching, and expiry. The React shell keeps
loading, error, empty, and localized states while Django remains the login,
callback, logout, and rollback authority.

`make install-prereqs` runs `scripts/install-prereqs.sh`, which supports:

- **macOS** via Homebrew (`brew install python@3.12`, `poetry`, Docker Desktop cask).
- **Linux** via `apt` (Ubuntu/Debian), `dnf` (Fedora/RHEL), or `pacman` (Arch).
- **Windows Subsystem for Linux (WSL2)** using the same `apt` path.
- **Native Windows** prints manual `winget` instructions.

If you already have Python, Poetry, and Docker installed, you can skip this step.

## Dependency installation security

CI and the production Docker build configure Poetry with `installer.only-binary = ":all:"` before installing dependencies. This fails closed if any locked dependency has no compatible wheel, rather than executing package build scripts from a source distribution. Setting `installer.no-binary = false` is not equivalent: it permits wheels but still allows source distributions as a fallback. Poetry itself is installed by pip with `--only-binary :all:`, and dependency artifact hashes (including wheels) are recorded in `poetry.lock`. The Docker install also uses `--no-root`, so it does not build the application project.

If SonarCloud reports `docker:S8541` on the Dockerfile's `poetry install` despite these controls, review it as a false positive for source-build execution: Poetry is explicitly restricted to compatible wheels and fails instead of running source build scripts. Keep the wheel-only setting in place; reassess the finding if the install policy changes.

The November 15 SonarCloud `githubactions:S8541` findings (`AaGvJIrdlEjyCxiSRzW9` and `AaGvJIrdlEjyCxiSRzXA`) predate the wheel-only policy. The earlier `installer.no-binary = false` setting merely permits wheels; it does not prevent fallback to source builds. The CI jobs now require wheels, use `--no-root`, and the lockfile contains only registry dependencies with SHA-256 hashes and wheels. The dependency security test guards those lockfile assumptions because direct Git, URL, or path dependencies may bypass the wheel-only policy. Wheel availability in the lockfile does not guarantee compatibility with every CI platform: the install must still succeed on each platform.

If SonarCloud still reports these CI findings after a fresh scan, review them as potential false positives against the current workflow and lockfile rather than assuming the earlier scan reflects the current policy. This does not certify the contents of the wheels or Poetry's own dependencies; the policy specifically prevents source-distribution build scripts.

If a future dependency lacks a compatible wheel, replace it or explicitly review and document an exception; do not silently disable the wheel-only policy.

## Local security scans

Install the project's dependencies with `poetry install --no-root`, install
[OWASP ZAP](https://www.zaproxy.org/download/) and a compatible Java runtime,
then run `make install-hooks`. The pre-commit hooks run Semgrep with the same
Python and Django rules used in CI, followed by a passive ZAP scan. Set
`ZAP_PATH` to the ZAP `zap.sh` executable if it is not on `PATH`; set
`JAVA_HOME` if Java is not on `PATH`. The first Semgrep run installs its
isolated hook dependencies and downloads its rules.

Run both scans on demand with `poetry run pre-commit run --all-files`. Findings
are printed but do not block commits; missing tools, scan errors and incomplete
scans do. The ZAP hook starts a temporary, localhost-only Django instance with a
fresh SQLite database and test settings. It excludes environment files, media,
imports, databases and symlinks from its source copy, and removes the temporary
files after the scan. ZAP runs in silent mode, does not submit forms or perform
active attacks, and scopes its spider to the local instance.

The dynamic scan covers only unauthenticated pages under test settings; its
findings do not establish production behaviour or cover authenticated routes.
Review the reports rather than treating a passing hook as a security guarantee.

## Makefile targets

Use the Makefile to install dependencies, run migrations, start the app, and run tests:

```bash
make install
make migrate
make run
make db-stop
make db-reset
make test
make test-fast
```

Production backup targets (run on the remote server via Ansible):

```bash
make backup          # media + database
make backup-media
make backup-database
```

`make run` starts Django on `127.0.0.1:8000` after applying migrations. Override the host or port if needed:

```bash
make run HOST=0.0.0.0 PORT=8080
```

### Local Postgres lifecycle via docker-compose

- `make run` automatically starts `db` with `docker compose up -d db`, waits for readiness, runs migrations, then starts Django.
- `make migrate` and `make run` explicitly use local development security settings (`DEBUG=True` and `SECURE_SSL_REDIRECT=False`); production Docker/Ansible commands continue to use their environment files.
- `make db-stop` gracefully stops the Postgres container.
- `make db-reset` is destructive: it removes containers and volumes, recreates `db`, and waits for readiness.
- `make db-snapshot` writes a `pg_dump` snapshot to `db_backups/`.

Troubleshooting:
- If `db` fails to become ready, run `docker compose ps` and `docker compose logs db`.
- If port `5432` is busy on the host, change `POSTGRES_PORT` and adjust the compose port mapping.
- If migrations fail with authentication errors, verify `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_HOST` in `src/.env`.

## Environment and database

- `settings/settings.py` loads `src/.env` → falls back to checked-in `src/.env.template` → root `.env`/`.env.template` (first value per variable wins). The template has working defaults, so no `.env` is needed for dev or tests.
- DB: Postgres when `POSTGRES_DB` is set (docker-compose `db` service, postgres:18), else sqlite at `src/db.sqlite3`. Dev server uses Postgres via `make run`.
- `HANKO_API_URL` is required for real logins; `MAILERSEND_API_TOKEN` for invitation emails (django-anymail MailerSend backend via `EMAIL_BACKEND`/`ANYMAIL` settings; not SMTP). `DEFAULT_FROM_EMAIL` must be an address on the verified MailerSend domain. Django 6.1 deprecates `EMAIL_BACKEND` in favour of its new `MAILERS` framework — Anymail 15.x still targets the classic backend API; revisit when Anymail supports `MAILERS`.

## Test suites

| Target | What it runs |
| --- | --- |
| `make test` | Full unit suite (`pytest -q`), parallel with xdist. No Postgres or Docker needed: pytest-env clears `POSTGRES_*` so pytest-django uses SQLite. |
| `make test-serial` | Unit suite without xdist parallelism (`-n0`), useful to reproduce ordering issues. |
| `make test-profile` | Serial run with the 25 slowest tests listed (`--durations=25`). |
| `make test-fast` | Quick smoke subset: form/model editable-field coverage tests only. |
| `make test-bdd` | pytest-bdd scenarios in `tests/bdd`. |
| `make test-coverage` | Unit suite with branch coverage for `src/shop`, `src/car_docs`, `src/settings`. |
| `make test-e2e` | Selenium (headless Firefox) end-to-end suite against a live dev server. |
| `make js-check` | First-party JavaScript lint and focused Node.js tests (requires Node.js >=20.19 and npm). |

Focused runs:

```bash
poetry run pytest src/shop/tests/test_auth.py -k NameFragment          # by test name
poetry run pytest src/shop/tests/test_auth.py::TestClass::test_name    # single test
```

### Unit test conventions

- pytest-django is configured through `pytest.ini`; tests collect from `src` and `tests/bdd`.
- Shop unit tests live in the `src/shop/tests/` package, one module per domain: `test_auth`, `test_fleet_sharing`, `test_shops`, `test_cars`, `test_forms`, `test_attachments`, `test_importers`, `test_exporters`, `test_views`, `test_security`. Shared fakes and file signatures are in `src/shop/tests/helpers.py`.
- Auth mocking: `@patch('shop.auth.requests.get', ...)` for the Hanko API; authenticate test clients via `self.client.session['hanko_session_token'] = '...'` + `.save()`.
- Email mocking: `@patch('shop.models.fleet.send_mail')` for invitations, `@patch('anymail.backends.base_requests.requests.Session', return_value=fake_session)` for the MailerSend/Anymail backend (see `src/shop/tests/test_email.py`).
- `settings/test_settings.py` adds fast password hashing (MD5), a per-process temporary `MEDIA_ROOT`, and forces `django.core.mail.backends.locmem.EmailBackend` so no test reaches the MailerSend API.

### Dashboard fleet context and caching

- The dashboard is contextualized to the mechanic's selected fleet. The fleet
  switcher and fleet creation action are shown in a separate sidebar section
  only when `ShopUser.is_mechanic` is true; regular users cannot switch or
  create fleets.
- Fleet detail URLs select the accessible fleet in the session and redirect
  to the dashboard. The dashboard then shows that fleet's cars, maintenance
  queue, reports, and metrics.
- Dashboard data is cached for 60 seconds using keys scoped by authenticated
  user and selected fleet (`dashboard:v1:<user-id>:<fleet-id-or-all>`).
  Production uses the shared Redis-backed `dashboard` cache alias; tests use
  an isolated local-memory cache.

### End-to-end suite (`make test-e2e`)

The e2e suite drives a real dev server with headless Firefox:

1. Installs the `test,e2e` dependency groups.
2. Deletes and re-creates a **dedicated SQLite database** at `/tmp/open-car-fleet-e2e-<port>.sqlite3` (override with `E2E_DB=`), running migrations on it.
3. Starts the server with `DJANGO_SETTINGS_MODULE=settings.test_settings`, `E2E_DB_PATH`, `DEBUG=True`, `HANKO_API_URL=''`, and cleared `POSTGRES_*` variables, then waits for `/login/` to respond.
4. Runs `pytest -q -n0 tests/e2e` with the same environment, so the pytest process and the server **share the same database**. Fixture data created through the ORM is visible to the server.

The server and pytest must never use different databases: fixtures that create users, fleets, or cars via the ORM are invisible to the server otherwise, and every browser navigation 404s or times out.

Browser setup:

- Firefox is launched headless; override the binary with `FIREFOX_BIN=/path/to/firefox` (CI installs Firefox with `browser-actions/setup-firefox@v1`).
- Sessions are signed in through the DEBUG-only `/set-test-session/` helper, which accepts the email in the POST body and creates a session without a Hanko token so the auth middleware skips revalidation.

### CI

CI is `.github/workflows/test.yml`: the unit suite runs in Fedora and a separate PR job installs Firefox with `browser-actions/setup-firefox@v1` before running `make test-e2e`.

The API contract/parity job also runs `src/api/tests/test_api.py`,
`src/shop/tests/test_health.py`, `src/shop/tests/test_worker.py`, and staged
attachment tests. Use those focused tests when changing the migration seam.

## Documentation site

Documentation is published from the `docs/` Markdown sources with MkDocs
Material. Install the documentation tooling and preview changes locally:

```bash
python -m pip install --only-binary :all: -r docs/requirements.txt
mkdocs serve
```

Build the site with the same strict checks used by GitHub Actions:

```bash
python scripts/check_public_docs.py
mkdocs build --strict
```

Pull requests build the site, validate local links and public-content safety,
and check external links. A scheduled weekly workflow repeats the freshness
and link checks. When application, deployment, security, or developer workflow
behaviour changes, update the relevant documentation in the same pull request.

## Translations (en-ca / fr-ca)

Use Canadian English in documentation and user-facing English text, including
Canadian spelling and terminology. The English locale is `en-ca`; French
Canadian translations use `fr-ca`.

Templates use `{% translate %}`. After adding user-facing strings:

```bash
poetry run python src/manage.py makemessages -l en_CA -l fr_CA
poetry run python src/manage.py compilemessages
```

Update `src/locale/*/LC_MESSAGES/django.po` with the new translations.

## Migrations guard

```bash
make check-migrations
```

Fails when model changes are missing migrations. Data migrations that query `ContentType` must use `get_or_create` (not `get`): content type rows are only created by `post_migrate` after all migrations run, so `get` crashes on fresh databases.

## CI coverage

The test workflow keeps the migration and deployment boundaries visible in CI:

- Python tests cover Django, FastAPI/OpenAPI contracts, uploads, localization,
  authorization, worker retries/idempotency, and dependency outage responses.
- JavaScript checks run linting, React-shell behavior tests, and the production
  Vite build.
- Firefox E2E tests cover protected-page redirects, responsive accessibility,
  fleet sharing, inspections, and unified attachments.
- `make validate-deployment` validates both development and production Compose
  manifests without starting services. Production monitoring remains private
  and Tailscale-only; CI does not weaken those deployment settings.

The API contract anchor and ADR are documented in
[API contracts](specifications/api-contracts.md) and
[ADR 0001](adr/0001-react-fastapi-worker-modularization.md).
