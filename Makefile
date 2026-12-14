.PHONY: backend-install backend-lint backend-test frontend-dev compose-up compose-down

backend-install:
	python -m pip install -e "backend[dev]"

backend-lint:
	cd backend && python -m ruff check .

backend-test:
	cd backend && python -m pytest

frontend-dev:
	cd frontend && npm run dev

compose-up:
	docker compose up -d

compose-down:
	docker compose down
