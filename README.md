<!-- docs-review: 2026-12-28 -->

[![Quality gate status](https://sonarcloud.io/api/project_badges/measure?project=JeffLabonte_open-car-fleet&metric=alert_status)](https://sonarcloud.io/summary/new_code?id=JeffLabonte_open-car-fleet) | [![codecov](https://codecov.io/github/JeffLabonte/open-car-fleet/branch/main/graph/badge.svg?token=4VNRDDQEBS)](https://codecov.io/github/JeffLabonte/open-car-fleet)

![Open Car Fleet logo](src/public/logo.png)

# Open Car Fleet

Open Car Fleet is an open-source Django 6 application for automotive maintenance management.
It helps individuals and shared fleets organize vehicles, plan maintenance work, and record completed service reports in one place.

## Project description

- Manage fleets and memberships with role-based access.
- Track cars with key identity and maintenance context.
- Plan and assign work jobs to mechanics or known shops.
- Record maintenance reports with dates, mileage, notes, and attachments.
- Import normalized CSV datasets and export fleet backups to Excel.

## Quick start

On a fresh machine, install the prerequisites once (Python >= 3.12, Poetry, Docker):

```bash
make install-prereqs   # macOS (Homebrew), Linux (apt/dnf/pacman), or WSL
```

Then install project dependencies and run the app:

```bash
make install   # poetry install --no-root --with test
make run       # starts Postgres (docker compose), migrates, runs the dev server
make test      # unit suite (SQLite, no Docker needed)
make js-check  # lint first-party JavaScript and run focused Node tests
```

To run the complete incremental React/FastAPI/worker stack locally:

```bash
make compose-config
make compose-up
```

The Compose web service delivers the React shell and proxies API requests to
FastAPI while legacy routes remain on the transitional Django service. Use
`make compose-down` to stop it; production traffic is not cut over by this
stack.

The dev server listens on `127.0.0.1:8000`; override with `make run HOST=0.0.0.0 PORT=8080`.

## Deploy

Deploy to a remote server with Ansible + Docker Compose over Tailscale:

```bash
# Make sure you are logged into Tailscale first:
#   tailscale up  (open the browser link and authenticate)
scripts/setup-ansible-inventory.sh   # create ansible/inventory.yml
scripts/prepare-env.sh --hanko-api-url https://your-hanko-api-url.hanko.io \
  --allowed-hosts "fleet.example.com" \
  --csrf-trusted-origins "https://fleet.example.com"
# Set production secrets in the owner-only src/.env.production file (see docs/security/secrets-management.md).
make ansible-ping                    # verify Tailscale + SSH connectivity
make ansible-deploy                  # install Docker, sync source, build, migrate, configure backups
```

Backups run hourly on the server. Trigger them manually with `make backup`, `make backup-media`, or `make backup-database`.

See [docs/deployment.md](docs/deployment.md) for the full deployment guide.

## Documentation

The full documentation site is published at
<https://jefflabonte.github.io/open-car-fleet/>.

| Document | Contents |
| --- | --- |
| [docs/management-commands.md](docs/management-commands.md) | `import_csv`, `export_fleet`, `convert_user_to_mechanic`; CSV import schemas. |
| [docs/development.md](docs/development.md) | Makefile targets, environment, test suites, translations, migrations guard. |
| [docs/deployment.md](docs/deployment.md) | Ansible + Docker Compose deployment, media persistence, and hourly backups. |
| [docs/branding.md](docs/branding.md) | Logo-inspired accent colors and CSS variables. |

## Architecture at a glance

Django 6 vehicle maintenance app (Poetry, Python ≥3.12) with two apps:

- `shop`: fleets, cars, work jobs, reports, memberships, and attachments.
- `car_docs`: per-car document notes and files.

Custom user model `shop.ShopUser`; authentication is Hanko-based (passkeys) with a Django session bridge. See [docs/development.md](docs/development.md) for environment variables and database selection.

**Built with ❤️ from Canada 🇨🇦**
