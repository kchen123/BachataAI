# ── Stage 1: build the React app ──────────────────────────────────────────────
FROM node:24-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# ── Stage 2: FastAPI app (serves the React build at /) ────────────────────────
FROM python:3.13-slim

# System deps for opencv-python-headless (thumbnails)
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 libglib2.0-0 libsm6 libxrender1 libxext6 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .
COPY --from=frontend /frontend/dist ./frontend/dist

ENV PORT=8080
# FastAPI app (backend/main.py): JSON API under /api, React app at /
CMD exec uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 2 --proxy-headers --forwarded-allow-ips '*' --timeout-graceful-shutdown 30
