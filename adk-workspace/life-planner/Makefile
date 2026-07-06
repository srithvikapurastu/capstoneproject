# Life Planner — Makefile
# agent_dir = app  (scaffolded source directory)
AGENT_DIR := app
PORT      := 18081

.PHONY: install playground run test lint

install:
	uv sync

playground:
	uv run adk web $(AGENT_DIR) --host 127.0.0.1 --port $(PORT) --reload_agents

run:
	uv run uvicorn $(AGENT_DIR).agent_runtime_app:app --host 0.0.0.0 --port 8080 --reload

test:
	uv run pytest tests/ -v

lint:
	uv run ruff check $(AGENT_DIR)/
