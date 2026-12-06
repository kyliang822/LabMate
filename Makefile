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

# TEST-04 full-project gate must not succeed on a partial implementation.
check: check-async
	@echo 'MISSING T03-T05: reservation create/cancel, confirmed drafts, overlap and replay tests'
	@echo 'MISSING T05-T06: repair submission, work-order state transitions and integration tests'
	@echo 'MISSING T07-T09/T13: grounded SSE, interruption, safety and fixed-model contract tests'
	@echo 'MISSING T11: MCP discovery, validation, timeouts and confirmation contract tests'
	@echo 'MISSING T12: complete product recovery evidence'
	@echo 'MISSING AI-04: separate make eval-live entry point and true-model evidence'
	@exit 1
