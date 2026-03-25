VENV := .venv
PYTHON := $(VENV)/bin/python

.PHONY: setup-dev compile test check

setup-dev:
	./scripts/bootstrap-dev.sh

compile:
	$(PYTHON) -m compileall src tests

test:
	$(PYTHON) -m pytest -q

check:
	./scripts/check.sh
