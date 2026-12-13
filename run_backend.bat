@echo off
REM Start the FastAPI backend (API docs at http://localhost:8000/docs)
cd /d %~dp0
if exist .venv\Scripts\activate.bat call .venv\Scripts\activate.bat
python -m uvicorn backend.main:app --reload --port 8000
