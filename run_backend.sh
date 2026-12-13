#!/usr/bin/env sh
# Start the FastAPI backend (API docs at http://localhost:8000/docs)
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && . .venv/bin/activate
python -m uvicorn backend.main:app --reload --port 8000
