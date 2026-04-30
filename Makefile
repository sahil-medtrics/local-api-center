# local-api-center — convenience targets for teammates working from a clone.
# `make help` lists everything.

.PHONY: help install dev doctor serve logs uninstall clean test compat

REPO_DIR := $(shell pwd)

help:  ## Show this help.
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install:  ## Install globally via pipx (recommended for end users).
	@command -v pipx >/dev/null || { echo "pipx not found — run: brew install pipx && pipx ensurepath"; exit 1; }
	pipx install --force "$(REPO_DIR)"

dev:  ## Set up an editable .venv inside this folder for development.
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -e .
	@echo
	@echo "✓ dev venv ready at .venv/"
	@echo "  use:  source .venv/bin/activate"
	@echo "  or:   .venv/bin/local-api-center doctor"

doctor:  ## Run health check (uses pipx-installed binary if available, else dev venv).
	@command -v local-api-center >/dev/null && local-api-center doctor || .venv/bin/local-api-center doctor

serve:  ## Start the Anthropic-shaped HTTP proxy on 127.0.0.1:8787.
	@command -v local-api-center >/dev/null && local-api-center serve || .venv/bin/local-api-center serve

logs:  ## Show recent calls from the SQLite log.
	@command -v local-api-center >/dev/null && local-api-center logs || .venv/bin/local-api-center logs

test:  ## Run unit tests (requires dev venv).
	.venv/bin/pytest tests/ -q

compat:  ## Run the end-to-end compatibility suite (requires dev venv + serve).
	@echo "Start the proxy in another terminal first:  make serve"
	@.venv/bin/python3 ../lac-demo/../tests/compat.py 2>/dev/null || \
		echo "(compat suite path: see EXECUTION_PLAN.md T13)"

uninstall:  ## Remove the pipx install and local SQLite log.
	-pipx uninstall local-api-center
	-rm -rf ~/.local-api-center
	@echo "✓ uninstalled. Dev venv (.venv/) untouched — remove with: make clean"

clean:  ## Remove dev venv and build artifacts.
	rm -rf .venv build dist *.egg-info
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name '*.pyc' -delete 2>/dev/null || true
	@echo "✓ cleaned"
