PYTHON ?= python3

.PHONY: migrate test-unit test-async check-local check-async check-security check
migrate:
	$(PYTHON) -m scripts.migrate

test-unit:
	$(PYTHON) -m pytest -q tests/unit

test-async:
	$(PYTHON) -m pytest -q tests/unit tests/integration

check-local:
	$(PYTHON) -m ruff check backend worker scripts tests ai_service mcp_server
	$(MAKE) test-unit PYTHON=$(PYTHON)
	npm --prefix web run build

check-async: check-local
	$(MAKE) test-async PYTHON=$(PYTHON)

check-security:
	$(PYTHON) -m scripts.check_security

# AI-04 is checked separately with make eval-live and independent review.
check: check-async

.PHONY: eval-live
eval-live:
	$(PYTHON) -m scripts.eval_live $(EVAL_ARGS)
