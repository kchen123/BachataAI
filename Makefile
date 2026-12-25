.PHONY: venv install dev frontend test lint

venv:
	python -m venv venv

install:
	venv/Scripts/pip install -r requirements.txt
	cd frontend && npm install

frontend:
	cd frontend && npm run build

dev:
	venv/Scripts/python -m uvicorn backend.main:app --reload --port 8000

test:
	venv/Scripts/python -m pytest tests --ignore=tests/test_analysis_e2e.py

lint:
	cd frontend && npm run typecheck && npm run lint
