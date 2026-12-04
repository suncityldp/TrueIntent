# Multi-stage production Dockerfile for TrueIntent
FROM node:20-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/backend \
    TRUEINTENT_DB=/app/data/trueintent.sqlite3

COPY backend/requirements.txt ./backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/ ./backend/
COPY examples/ ./examples/
COPY reports/*.json ./reports/
COPY .agents/ ./.agents/
COPY --from=frontend-builder /app/frontend/dist ./frontend/dist

RUN mkdir -p /app/data
EXPOSE 8000

CMD ["uvicorn", "trueintent.api:app", "--host", "0.0.0.0", "--port", "8000"]
