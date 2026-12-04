PYTHON     := python3.12
VENV       := venv
PIP        := $(VENV)/bin/pip
PY         := $(VENV)/bin/python
PORT       := $(shell awk 'BEGIN{srand(); print int(rand()*4000+5000)}')

.DEFAULT_GOAL := help

.PHONY: help
help:
	@echo ""
	@echo "  Infinus — available targets"
	@echo ""
	@echo "  make install         Create virtualenv and install dependencies"
	@echo "  make dev             Start local dev server (random port 5000-9000)"
	@echo "  make demo            Same, serving the dummy guide the tests use"
	@echo "  make test            Run the whole suite"
	@echo "  make test-fast       Run everything except the browser tests"
	@echo "  make coverage        Run the fast suite and report coverage"
	@echo "  make gate            Run the deploy gate (what CI and Jenkins run)"
	@echo "  make screenshots     Rewrite the local visual baseline"
	@echo "  make screenshots-ci  Rewrite the baseline the pipeline uses"
	@echo "  make lint            Check code style (pycodestyle)"
	@echo "  make api-key         New publishing key and the hash to deploy"
	@echo "  make clean           Remove venv and compiled files"
	@echo ""

.PHONY: install
install: $(VENV)/bin/activate

$(VENV)/bin/activate: requirements.txt
	$(PYTHON) -m venv $(VENV)
	$(PIP) install --upgrade pip -q
	$(PIP) install -r requirements.txt -q
	$(PY) -m playwright install firefox

.PHONY: dev
dev: $(VENV)/bin/activate
	$(PY) -c "from app import app; app.run(debug=True, host='0.0.0.0', port=$(PORT))"

.PHONY: demo
demo: $(VENV)/bin/activate
	GUIDES_DIR=tests/fixtures/guides $(MAKE) dev

.PHONY: test
test: $(VENV)/bin/activate
	$(VENV)/bin/pytest tests/ -v

.PHONY: test-fast
test-fast: $(VENV)/bin/activate
	$(VENV)/bin/pytest tests/ -q --ignore=tests/test_responsive.py

.PHONY: coverage
coverage: $(VENV)/bin/activate
	$(PY) -m coverage run -m pytest tests/ -q --ignore=tests/test_responsive.py
	$(PY) -m coverage report --sort=miss

.PHONY: gate
gate: $(VENV)/bin/activate
	PATH=$(VENV)/bin:$$PATH sh scripts/gate.sh

UPDATE_SCREENSHOTS ?= changed

.PHONY: screenshots
screenshots: $(VENV)/bin/activate
	UPDATE_SCREENSHOTS=$(UPDATE_SCREENSHOTS) $(VENV)/bin/pytest -q tests/test_responsive.py

.PHONY: screenshots-ci
screenshots-ci:
	UPDATE_SCREENSHOTS=$(UPDATE_SCREENSHOTS) sh scripts/update_ci_screenshots.sh

.PHONY: lint
lint: $(VENV)/bin/activate
	$(VENV)/bin/pycodestyle app run.py tests scripts --max-line-length=100

.PHONY: api-key
api-key:
	@python3 -c "import hashlib, secrets; k = 'inf_' + secrets.token_urlsafe(32); \
	print('key  (give it to the agent, keep it secret):', k); \
	print('hash (add it to API_KEY_HASHES):           ', hashlib.sha256(k.encode()).hexdigest())"

.PHONY: clean
clean:
	rm -rf $(VENV)
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	@echo "Cleaned."
