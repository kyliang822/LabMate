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
	node tests/e2e/session-policy.mjs

check-async: check-local
	$(MAKE) test-async PYTHON=$(PYTHON)

check-security:
	$(PYTHON) -m scripts.check_security

# TEST-04 code gate; release evidence is checked separately.
check: check-async

.PHONY: release-check
release-check:
	$(MAKE) check PYTHON=$(PYTHON)
	$(MAKE) test-browser PYTHON=$(PYTHON)
	$(MAKE) check-security PYTHON=$(PYTHON)
	$(MAKE) eval-live PYTHON=$(PYTHON)

.PHONY: eval-live
eval-live:
	$(PYTHON) -m scripts.eval_live $(EVAL_ARGS)

.PHONY: test-browser
test-browser:
	npm --prefix web run build
	$(PYTHON) -m pytest -q tests/browser

.PHONY: check-course8
check-course8:
	$(PYTHON) -m scripts.course_async_acceptance --output $(COURSE_EVIDENCE)
