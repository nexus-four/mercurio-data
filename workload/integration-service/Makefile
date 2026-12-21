.PHONY: sync lint test run

sync:
	uv sync --locked --group dev

lint:
	uv run --locked --group dev ruff check internal

test:
	uv run --locked --group dev pytest

run:
	uv run --locked integration-service
