.PHONY: help install install-client dev serve test lint docker-up clean

VENV = .venv
PYTHON = $(VENV)/bin/python
PIP = $(VENV)/bin/pip

help:
	@echo "tagarela development targets:"
	@echo "  install        Install system deps + tagarela[server] via scripts/install.sh"
	@echo "  install-client Install system deps + tagarela (client-only, no torch)"
	@echo "  dev            Create venv (if missing) + pip install -e .[dev]"
	@echo "  serve          Start the TTS server"
	@echo "  test           Run pytest"
	@echo "  lint           Run ruff + mypy"
	@echo "  docker-up      Build and start Docker Compose stack"
	@echo "  clean          Remove build artifacts (keeps .venv and .git)"

install:
	bash scripts/install.sh

install-client:
	bash scripts/install.sh --client-only

dev: $(VENV)/bin/activate
	$(PIP) install -e .[dev]

$(VENV)/bin/activate:
	python3 -m venv $(VENV)

serve:
	$(VENV)/bin/tagarela serve

test:
	$(VENV)/bin/pytest -q

lint:
	$(VENV)/bin/ruff check .
	$(VENV)/bin/mypy src

docker-up:
	docker compose -f docker/docker-compose.yml up -d --build

clean:
	find . -type d -name __pycache__ -not -path './.git/*' -exec rm -rf {} +
	find . -type d -name .pytest_cache -not -path './.git/*' -exec rm -rf {} +
	find . -type d -name '*.egg-info' -not -path './.git/*' -exec rm -rf {} +
	find . -type d -name build -not -path './.git/*' -not -path './.venv/*' -exec rm -rf {} +
	find . -type d -name dist -not -path './.git/*' -not -path './.venv/*' -exec rm -rf {} +
