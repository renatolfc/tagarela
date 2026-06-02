.PHONY: help install install-client dev serve test lint docker-up clean

help:
	@echo "tagarela development targets:"
	@echo "  install        Install system deps + server stack via scripts/install.sh"
	@echo "  install-client Install system deps + client-only via scripts/install.sh"
	@echo "  dev            uv sync the dev environment (no torch/[server])"
	@echo "  serve          Start the TTS server"
	@echo "  test           Run pytest"
	@echo "  lint           Run ruff + basedpyright"
	@echo "  docker-up      Build and start Docker Compose stack"
	@echo "  clean          Remove build artifacts (keeps .venv and .git)"

install:
	bash scripts/install.sh

install-client:
	bash scripts/install.sh --client-only

dev:
	uv sync --extra dev

serve:
	uv run tagarela serve

test:
	uv run pytest -q

lint:
	uv run ruff check .
	uv run basedpyright src

docker-up:
	docker compose -f docker/docker-compose.yml up -d --build

clean:
	find . -type d -name __pycache__ -not -path './.git/*' -exec rm -rf {} +
	find . -type d -name .pytest_cache -not -path './.git/*' -exec rm -rf {} +
	find . -type d -name '*.egg-info' -not -path './.git/*' -exec rm -rf {} +
	find . -type d -name build -not -path './.git/*' -not -path './.venv/*' -exec rm -rf {} +
	find . -type d -name dist -not -path './.git/*' -not -path './.venv/*' -exec rm -rf {} +
