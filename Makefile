.PHONY: install install-prereqs install-hooks db-up db-wait db-stop db-reset db-snapshot migrate run compose-config validate-deployment cutover-gate compose-up compose-down compose-logs web-build test test-serial test-profile test-fast test-bdd test-coverage test-e2e js-check check-migrations translations check-tailscale ansible-ping ansible-deploy deploy backup backup-media backup-database lint lint-fix format format-check

POETRY ?= poetry
PYTHON ?= $(POETRY) run python
PYTEST ?= $(POETRY) run pytest
PYTEST_ARGS ?= -q
RUFF ?= $(POETRY) run ruff
ANSIBLE ?= ansible
ANSIBLE_PLAYBOOK ?= ansible-playbook
ANSIBLE_INVENTORY ?= ansible/inventory.yml
HOST ?= 0.0.0.0
PORT ?= 8000
DB_WAIT_SECONDS ?= 60
E2E_HOST ?= 127.0.0.1
E2E_PORT ?= 8000
E2E_BASE_URL ?= http://$(E2E_HOST):$(E2E_PORT)
E2E_WAIT_SECONDS ?= 60
# The host-side make targets are for local development, not production. Keep
# Django from inheriting production HTTPS enforcement from the env files.
DEV_DJANGO_ENV = DEBUG=True SECURE_SSL_REDIRECT=False
# Dedicated SQLite database shared by the e2e server and the pytest process.
# POSTGRES_* must stay empty so both processes resolve to this file.
E2E_DB ?= /tmp/open-car-fleet-e2e-$(E2E_PORT).sqlite3
E2E_DJANGO_ENV = \
	DEBUG=True \
	HANKO_API_URL='' \
	DJANGO_SETTINGS_MODULE=settings.test_settings \
	E2E_DB_PATH=$(E2E_DB) \
	POSTGRES_DB= \
	POSTGRES_USER= \
	POSTGRES_PASSWORD= \
	POSTGRES_HOST= \
	POSTGRES_PORT=

install:
	$(POETRY) install --no-root --with test

install-prereqs:
	bash scripts/install-prereqs.sh

install-hooks:
	$(POETRY) run pre-commit install --install-hooks
	install -m 755 scripts/pre-push "$$(git rev-parse --git-path hooks/pre-push)"

check-tailscale:
	ANSIBLE_INVENTORY="$(ANSIBLE_INVENTORY)" bash scripts/check-tailscale.sh

ansible-ping: check-tailscale
	$(ANSIBLE) production -i $(ANSIBLE_INVENTORY) -m ping

# Extra flags passed to ansible-playbook. Use `--ask-become-pass` if you did not
# store ansible_become_password in ansible/inventory.yml.
ANSIBLE_BECOME_FLAGS ?=

ansible-deploy: check-tailscale
	$(ANSIBLE_PLAYBOOK) -i $(ANSIBLE_INVENTORY) $(ANSIBLE_BECOME_FLAGS) ansible/playbook.yml

deploy: ansible-deploy

BACKUP_TARGETS := backup-media backup-database

$(BACKUP_TARGETS): backup-%: check-tailscale
	$(ANSIBLE) production -i $(ANSIBLE_INVENTORY) -b -a "/opt/open-car-fleet/scripts/backup-$*.sh"

backup: $(BACKUP_TARGETS)

db-up:
	docker compose up -d db

db-wait:
	@elapsed=0; \
	while [ $$elapsed -lt $(DB_WAIT_SECONDS) ]; do \
		container_id=$$(docker compose ps -q | while read cid; do \
			service=$$(docker inspect --format='{{index .Config.Labels "com.docker.compose.service"}}' $$cid 2>/dev/null || true); \
			if [ "$$service" = "db" ]; then echo $$cid; break; fi; \
		done); \
		if [ -n "$$container_id" ]; then \
			health=$$(docker inspect --format='{{if .State.Health}}{{.State.Health.Status}}{{else}}{{.State.Status}}{{end}}' $$container_id); \
			if [ "$$health" = "healthy" ] || [ "$$health" = "running" ]; then \
				echo "Database is ready ($$health)."; \
				exit 0; \
			fi; \
			echo "Waiting for database ($$health)..."; \
		else \
			echo "Waiting for database container..."; \
		fi; \
		sleep 2; \
		elapsed=$$((elapsed + 2)); \
	done; \
	echo "Database did not become ready within $(DB_WAIT_SECONDS)s."; \
	docker compose ps; \
	exit 1

db-stop:
	docker compose stop db

db-reset:
	# Destructive: removes the Postgres container and named volume data.
	docker compose down -v --remove-orphans
	docker compose up -d db
	$(MAKE) db-wait

migrate: db-up db-wait
	$(DEV_DJANGO_ENV) $(PYTHON) src/manage.py migrate

run: install migrate
	$(DEV_DJANGO_ENV) $(PYTHON) src/manage.py runserver $(HOST):$(PORT)

compose-config:
	docker compose config

validate-deployment:
	@set -eu; \
	created=''; \
	cleanup() { for file in $$created; do rm -f "$$file"; done; }; \
	trap cleanup EXIT INT TERM; \
	if [ ! -f src/.env ]; then cp src/.env.template src/.env; created="src/.env"; fi; \
	if [ ! -f src/.env.database ]; then \
		grep '^POSTGRES_' src/.env > src/.env.database; \
		created="$$created src/.env.database"; \
	fi; \
	if [ ! -f src/.env.monitoring ]; then \
		grep -E '^(GRAFANA_ADMIN_PASSWORD|GRAFANA_ROOT_URL)=' src/.env > src/.env.monitoring; \
		created="$$created src/.env.monitoring"; \
	fi; \
	docker compose config --quiet; \
	docker compose -f docker-compose.prod.yml config --quiet

cutover-gate:
	@test -n "$(EVIDENCE)" || (echo "EVIDENCE=path/to/cutover-evidence.json is required" >&2; exit 2)
	$(PYTHON) scripts/cutover-gate.py --evidence "$(EVIDENCE)" $(if $(METRICS_OUTPUT),--prometheus-output "$(METRICS_OUTPUT)",)

compose-up:
	docker compose up --build -d

compose-down:
	docker compose down

compose-logs:
	docker compose logs -f $(SERVICE)

web-build:
	npm ci
	npm run web:build

test:
	$(PYTEST) $(PYTEST_ARGS)

js-check:
	npm ci
	npm run check

test-serial:
	$(PYTEST) $(PYTEST_ARGS) -n0

test-profile:
	$(PYTEST) $(PYTEST_ARGS) -n0 --durations=25

check-migrations:
	DEBUG=True DJANGO_SECRET_KEY=check-only-secret $(PYTHON) src/manage.py makemigrations --check --no-input

test-fast:
	$(PYTEST) $(PYTEST_ARGS) src/shop/tests/test_forms.py -k FormEditableFieldsCoverageTests

test-bdd:
	$(PYTEST) $(PYTEST_ARGS) tests/bdd

test-coverage:
	$(PYTEST) $(PYTEST_ARGS) --cov=src/shop --cov=src/car_docs --cov=src/settings --cov-branch --cov-report=term-missing

test-e2e:
	$(POETRY) install --no-root --with test,e2e
	rm -f $(E2E_DB)
	$(E2E_DJANGO_ENV) $(PYTHON) src/manage.py migrate --noinput
	@server_pid=''; \
	cleanup() { if [ -n "$$server_pid" ]; then kill "$$server_pid" 2>/dev/null || true; fi; }; \
	trap cleanup EXIT INT TERM; \
	$(E2E_DJANGO_ENV) $(PYTHON) src/manage.py runserver $(E2E_HOST):$(E2E_PORT) --noreload > /tmp/open-car-fleet-e2e.log 2>&1 & \
	server_pid=$$!; \
	for attempt in $$(seq 1 $(E2E_WAIT_SECONDS)); do \
		if curl --fail --silent $(E2E_BASE_URL)/login/ >/dev/null; then break; fi; \
		if [ "$$attempt" -eq "$(E2E_WAIT_SECONDS)" ]; then cat /tmp/open-car-fleet-e2e.log; exit 1; fi; \
		sleep 1; \
	done; \
	$(E2E_DJANGO_ENV) E2E_BASE_URL=$(E2E_BASE_URL) $(PYTEST) $(PYTEST_ARGS) -n0 tests/e2e

db-snapshot: db-up db-wait
	@mkdir -p db_backups
	@timestamp=$$(date +%Y%m%d_%H%M%S); \
	outfile="db_backups/db_snapshot_$$timestamp.sql"; \
	docker compose exec -T db sh -c 'pg_dump -U "$${POSTGRES_USER:-open_garage_user}" -d "$${POSTGRES_DB:-open_garage}"' > "$$outfile"; \
	echo "Database snapshot written to $$outfile"

translations: install
	$(POETRY) run python src/manage.py makemessages -l en_CA -l fr_CA

lint:
	$(RUFF) check src tests conftest.py

lint-fix:
	$(RUFF) check --fix src tests conftest.py

format:
	$(RUFF) format src tests conftest.py

format-check:
	$(RUFF) format --check src tests conftest.py
