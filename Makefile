.PHONY: venv install test unit invariants regression ruff check clean run sample compare docker-build docker-run

VENV := .venv
PY   := $(VENV)/bin/python
PIP  := $(VENV)/bin/pip

venv:
	python3 -m venv $(VENV)

install: venv
	$(PIP) install -e ".[dev]"

test:
	$(PY) -m pytest

unit:
	$(PY) -m pytest tests/unit

invariants:
	$(PY) -m pytest tests/invariants

regression:
	$(PY) -m pytest tests/regression

ruff:
	$(VENV)/bin/ruff check src tests

check: test ruff

sample:
	$(PY) scripts/demo.py

run:
	docker build -t aegismm .
	docker run --rm aegismm python scripts/demo.py

# Programmatic interface: run all 8 scenarios, return a metrics dict (no output)
compare:
	$(PY) -c "from aegismm.backtest.runner import compare_strategies; compare_strategies()"

docker-build:
	docker build -t aegismm:latest .

docker-run:
	docker run --rm aegismm:latest

clean:
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
