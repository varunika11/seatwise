# 1) Build the frontend (same Node version as package-lock was made with)
FROM node:26.13.1-slim AS frontend
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# 2) Run the API, which also serves the built frontend
FROM python:3.14.6-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir --only-binary=:all: -r backend/requirements.txt
COPY backend/app backend/app
COPY --from=frontend /build/frontend/dist frontend/dist
RUN useradd --create-home appuser
USER appuser
WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK CMD python -c "import os,urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\",\"8000\")}/api/health', timeout=3)"
# One worker: the rate limits are kept in memory. --no-proxy-headers keeps request.client as the
# real peer; the app finds the client IP itself from X-Forwarded-For (TRUSTED_PROXY_HOPS).
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --no-proxy-headers"]
