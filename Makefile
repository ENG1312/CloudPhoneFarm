.PHONY: help up down logs build restart test-backend dev-backend dev-frontend secrets

help:
	@echo "CloudPhoneFarm — common tasks"
	@echo "  make secrets        generate SECRET_KEY / AGENT_TOKEN candidates"
	@echo "  make up             docker compose up -d --build (control plane + dashboard)"
	@echo "  make down           stop the stack"
	@echo "  make logs           follow backend + frontend logs"
	@echo "  make test-backend   run backend pytest suite (needs Python deps installed)"
	@echo "  make dev-backend    run FastAPI with autoreload on :8000"
	@echo "  make dev-frontend   run Vite dev server on :5173"

secrets:
	@echo "SECRET_KEY=$$(openssl rand -hex 48)"
	@echo "AGENT_TOKEN=$$(openssl rand -hex 32)"

up:
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f --tail=200

build:
	docker compose build

test-backend:
	cd backend && python -m pytest -q tests

dev-backend:
	cd backend && LOCAL_RUNTIME_ENABLED=true uvicorn app.main:app --reload --port 8000

dev-frontend:
	cd frontend && npm install && npm run dev
