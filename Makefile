.PHONY: help stats stats-csv install test test-core test-api test-parity sync-rules lint typecheck build web-build dev-api dev-web docker-build docker-up docker-down clean publish

PY := .venv/bin/python
PIP := .venv/bin/pip

help:
	@echo "Monorepo targets:"
	@echo "  install       Sync Python workspace and web dependencies"
	@echo "  test          Run core, API and parity tests"
	@echo "  test-core     Run core tests"
	@echo "  test-api      Run API tests"
	@echo "  lint          Ruff over Python sources"
	@echo "  typecheck     TypeScript typecheck for the web app"
	@echo "  dev-api       Run the API with reload on :8000"
	@echo "  dev-web       Run the web app on :5173"
	@echo "  build         Build core wheel and sdist"
	@echo "  web-build     Production build of the web app"
	@echo "  docker-build  Build API and web images"
	@echo "  docker-up     Start the stack with docker compose"
	@echo "  docker-down   Stop the stack"
	@echo "  stats         Usage report from the tracker (running docker stack, DAYS=30)"
	@echo "  stats-csv     Export tracker events as CSV to events.csv"
	@echo "  clean         Remove build artifacts and caches"
	@echo "  publish       Upload core to PyPI"

install:
	uv sync --package metadata-remover-api --extra dev
	pnpm install

test: test-core test-api test-parity

test-core:
	$(PY) -m pytest packages/core/tests -q

test-api:
	$(PY) -m pytest apps/api/tests -q

sync-rules:
	npm install --prefix tests/parity --no-save --no-package-lock ghostfile@latest
	cp tests/parity/node_modules/ghostfile/src/rules.json packages/core/src/metadata_remover/rules.json

test-parity:
	npm install --prefix tests/parity --no-save --no-package-lock ghostfile@latest
	$(PY) -m pytest tests/parity -q

lint:
	.venv/bin/ruff check packages/core/src packages/core/tests apps/api/src apps/api/tests tests

typecheck:
	pnpm --filter metadata-remover-web typecheck

dev-api:
	$(PY) -m uvicorn metadata_remover_api.main:app --reload --host 127.0.0.1 --port 8000

dev-web:
	pnpm --filter metadata-remover-web dev

build:
	$(PY) -m build packages/core --outdir dist

web-build:
	pnpm --filter metadata-remover-web build

docker-build:
	docker compose build

docker-up:
	docker compose up -d --build

docker-down:
	docker compose down

stats:
	docker compose exec -T api python -m metadata_remover_api.stats $(if $(DAYS),--days $(DAYS),)

stats-csv:
	docker compose exec -T api python -m metadata_remover_api.stats --csv - $(if $(DAYS),--days $(DAYS),) > events.csv
	@echo "Wrote events.csv"
clean:
	rm -rf dist build packages/core/dist packages/core/build packages/core/src/*.egg-info
	rm -rf apps/web/dist node_modules apps/web/node_modules
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .pytest_cache .ruff_cache

publish: build
	.venv/bin/twine upload dist/*

publish-test: build
	.venv/bin/twine upload --repository testpypi dist/*
