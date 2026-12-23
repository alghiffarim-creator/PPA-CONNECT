FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000 PPA_MODE=cloud PPA_SEALED_CHAT=1
WORKDIR /app/backend
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates postgresql-15 gosu && rm -rf /var/lib/apt/lists/*
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt && pip check
COPY backend/app ./app
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist
RUN useradd --create-home --uid 10001 ppa && chown -R ppa:ppa /app
COPY backend/railway-test.sh /usr/local/bin/railway-test.sh
EXPOSE 10000
CMD ["sh", "/usr/local/bin/railway-test.sh"]
