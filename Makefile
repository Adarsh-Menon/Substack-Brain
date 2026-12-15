COMPOSE := docker compose -f infra/docker-compose.yml --env-file .env

.PHONY: help start up migrate api stop reset nuke check lint typecheck test logs

help:
	@echo "start      bring up infra, wait for health, migrate, run the API (foreground)"
	@echo "stop       stop containers (data is kept in the Docker volume)"
	@echo "reset      empty every table (containers and schema stay)"
	@echo "nuke       remove containers AND the data volume"
	@echo "check      ruff + mypy + pytest (no Docker needed)"

.env:
	cp .env.example .env

start: .env up migrate api

up: .env
	$(COMPOSE) up -d --wait

migrate:
	uv run python -m kb.db.migrate

api:
	uv run uvicorn kb.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir kb

stop:
	$(COMPOSE) stop

reset:
	uv run python -m kb.db.migrate --reset

nuke:
	$(COMPOSE) down -v --remove-orphans

logs:
	$(COMPOSE) logs -f

lint:
	uv run ruff check kb tests
	uv run ruff format --check kb tests

typecheck:
	uv run mypy

test:
	uv run pytest -q

check: lint typecheck test
