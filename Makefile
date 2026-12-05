.PHONY: help setup check lint typecheck toml-lint test demo hooks

help: ## list targets
	@sed -nE 's/^([a-z-]+):.*## (.*)/\1\t\2/p' $(firstword $(MAKEFILE_LIST))

setup: ## uv sync and the git hook
	uv sync
	$(MAKE) hooks

check: lint typecheck toml-lint test ## every gate the hook runs

lint: ## ruff lint + format check
	uv run ruff check storage_engine
	uv run ruff format --check storage_engine

typecheck: ## ty
	uv run ty check storage_engine

toml-lint: ## taplo: TOML syntax + formatting
	uv run taplo check $(shell git ls-files '*.toml')
	uv run taplo fmt --check --config taplo.toml $(shell git ls-files '*.toml')

test: ## pytest
	uv run pytest -q

demo: ## the same workload through every engine
	uv run python -m storage_engine

hooks: ## install the git hook (prek, reading .pre-commit-config.yaml)
	command -v prek >/dev/null 2>&1 || uv tool install prek
	prek install
