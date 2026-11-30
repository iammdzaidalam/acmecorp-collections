.PHONY: up down install seed backend frontend test lint

up:            ## start MongoDB
	docker compose up -d --wait

down:
	docker compose down

install:       ## install back-end and front-end dependencies
	cd backend && uv sync
	cd frontend && npm install

seed:          ## restore the original data (clears conversations and payments)
	cd backend && uv run python -m scripts.seed

backend:       ## API on http://localhost:8000 (docs at /docs)
	cd backend && uv run uvicorn app.main:app --port 8000

frontend:      ## web app on http://localhost:5173
	cd frontend && npm run dev

test:
	cd backend && uv run pytest -q
	cd frontend && npm test

lint:
	cd backend && uv run ruff check . && uv run mypy
	cd frontend && npm run lint && npm run build
