.PHONY: help setup db-up db-down db-migrate migrate synth generate-synthetic ingest detect-similarity detect-network detect-pricing detect-payments detect-satellite detect-all score dev api dashboard frontend-dev frontend-build frontend-test test lint run-api run-dashboard

HAS_POETRY := $(shell command -v poetry 2>/dev/null)
ifeq ($(HAS_POETRY),)
  BIN := .venv/bin/
else
  BIN := poetry run 
endif

PYTHON ?= $(BIN)python
PYTEST ?= $(BIN)pytest
ALEMBIC ?= $(BIN)alembic
UVICORN ?= $(BIN)uvicorn
STREAMLIT ?= $(BIN)streamlit
RUFF ?= $(BIN)ruff

help:
	@echo "Project Watch - Available commands:"
	@echo "  make setup              Install dependencies via Poetry"
	@echo "  make db-up              Start PostgreSQL + PostGIS via Docker Compose"
	@echo "  make db-down            Stop Docker Compose services"
	@echo "  make db-migrate         Apply Alembic database migrations"
	@echo "  make synth              Generate and load 300-contract synthetic dataset"
	@echo "  make test               Run pytest test suite"
	@echo "  make lint               Run ruff linter"
	@echo "  make run-api            Start FastAPI server"
	@echo "  make run-dashboard      Start Streamlit dashboard"

setup:
	poetry install

db-up:
	docker compose up -d postgres

db-down:
	docker compose down

db-migrate:
	$(ALEMBIC) upgrade head

migrate: db-migrate

synth:
	$(PYTHON) -m project_watch.synthetic.generate

generate-synthetic: synth

ingest:
	$(PYTHON) -m project_watch.ingest.pipeline

detect-similarity:
	$(PYTHON) -m project_watch.detect.similarity

detect-network:
	$(PYTHON) -m project_watch.detect.network

detect-pricing:
	$(PYTHON) -m project_watch.detect.pricing

detect-payments:
	$(PYTHON) -m project_watch.detect.payments

detect-satellite:
	$(PYTHON) -m project_watch.detect.satellite

detect-all: detect-similarity detect-network detect-pricing detect-payments detect-satellite

score:
	$(PYTHON) -m project_watch.score.pipeline

test:
	$(PYTEST)

lint:
	$(RUFF) check project_watch tests

dev:
	@trap 'kill 0' INT TERM; \
	$(UVICORN) project_watch.api.main:app --host 0.0.0.0 --port 8000 & \
	(cd frontend && npm run dev) & \
	wait

api: run-api

dashboard: run-dashboard

run-api:
	$(UVICORN) project_watch.api.main:app --host 0.0.0.0 --port 8000 --reload

run-dashboard:
	$(STREAMLIT) run project_watch/dashboard/app.py --server.port 8501

frontend-dev:
	cd frontend && npm run dev

frontend-build:
	cd frontend && npm run build

frontend-test:
	cd frontend && npm test
