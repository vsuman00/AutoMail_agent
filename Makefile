VENV := .venv
PY := $(VENV)/bin/python

.PHONY: bootstrap db-up db-down dev test lint fmt typecheck migrate

bootstrap:        ## one-time setup: venv, deps, docker db, keychain key, migrate
	bash scripts/bootstrap.sh

db-up:            ## start PostgreSQL 16 in Docker
	docker compose up -d db

db-down:          ## stop the database container (data persists in the volume)
	docker compose down

dev: db-up        ## run the control-plane API with hot reload
	$(VENV)/bin/uvicorn app.main:app --reload

test:             ## run the test suite
	$(VENV)/bin/pytest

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

worker:           ## run the send worker (fake provider in dev)
	$(PY) -m app.workers.runner --queue send
