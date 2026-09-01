VENV := .venv
PY := $(VENV)/bin/python
COMPOSE_FILE := compose.yml

.PHONY: bootstrap db-up db-down dev web test test-e2e lint fmt typecheck migrate backup restore-drill

bootstrap:        ## one-time setup: venv, deps, docker db, keychain key, migrate
	bash scripts/bootstrap.sh

db-up:            ## start PostgreSQL 16 in Docker
	docker compose -f $(COMPOSE_FILE) up -d db

db-down:          ## stop the database container (data persists in the volume)
	docker compose -f $(COMPOSE_FILE) down

dev: db-up        ## run the control-plane API with hot reload
	$(VENV)/bin/uvicorn app.main:app --reload

web:              ## run the Next.js control-plane UI on :3000
	cd web && npm run dev

test:             ## run the test suite
	$(VENV)/bin/pytest

test-e2e: db-up   ## run serial browser regression tests against isolated automail_e2e
	cd web && npm run test:e2e

lint:             ## ruff lint + format check
	$(VENV)/bin/ruff check . && $(VENV)/bin/ruff format --check .

fmt:              ## ruff format + autofix
	$(VENV)/bin/ruff format . && $(VENV)/bin/ruff check --fix .

typecheck:        ## mypy strict on app/
	$(VENV)/bin/mypy app

migrate: db-up    ## apply database migrations
	$(VENV)/bin/alembic upgrade head

seed:             ## dev baseline: owner, identity, profile, claims, template
	$(PY) scripts/seed_dev.py

clean-data:       ## wipe all test data from database and start fresh
	$(PY) scripts/clean_data.py --confirm "$(CONFIRM)"

worker:           ## run all workers (send + inbound + reconcile + scheduler + followup + draft_qa + sheet_sync + retention)
	$(PY) -m app.workers.runner --queues send,inbound,reconcile,scheduler,followup,draft_qa,sheet_sync,retention

worker-send:      ## send worker only
	$(PY) -m app.workers.runner --queues send

gmail-auth:       ## [legacy] one-time Gmail OAuth via CLI — prefer Settings → Integrations in the UI
	$(PY) scripts/gmail_auth.py

sheets-auth:      ## [legacy] one-time Google Sheets OAuth via CLI — prefer Settings → Integrations in the UI
	$(PY) scripts/sheets_auth.py

backup:           ## encrypted pg_dump into data/backups (keeps 14)
	bash scripts/backup.sh

restore-drill:    ## restore the newest archive into a scratch DB and prove criterion 12
	$(PY) scripts/restore_drill.py
