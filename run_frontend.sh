#!/usr/bin/env sh
# Start the Streamlit frontend (opens http://localhost:8501)
cd "$(dirname "$0")"
[ -f .venv/bin/activate ] && . .venv/bin/activate
python -m streamlit run frontend/app.py
