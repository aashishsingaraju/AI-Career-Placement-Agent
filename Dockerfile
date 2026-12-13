# One image for both services; the start command decides which one runs.
#   backend : uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}
#   frontend: streamlit run frontend/app.py --server.port ${PORT:-8501} --server.address 0.0.0.0
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

COPY . .

EXPOSE 8000 8501
CMD ["sh", "-c", "uvicorn backend.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
