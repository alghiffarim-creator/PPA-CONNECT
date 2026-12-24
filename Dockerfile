FROM node:22-bookworm-slim AS frontend-build
WORKDIR /build/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM postgres:18-bookworm AS pg
FROM clamav/clamav-debian:stable AS signatures
FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=10000 PPA_MODE=cloud PPA_SEALED_CHAT=1 PPA_COMPACT_AV=1
WORKDIR /app/backend
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates clamav clamav-freshclam libpq5 liblz4-1 libzstd1 && rm -rf /var/lib/apt/lists/*
COPY --from=pg /usr/lib/postgresql/18/bin/pg_dump /usr/lib/postgresql/18/bin/pg_restore /usr/local/bin/
COPY --from=pg /usr/lib/x86_64-linux-gnu/libpq.so.5.* /usr/local/lib/
RUN ldconfig && pg_dump --version && pg_restore --version && sigtool --version
COPY --from=signatures /var/lib/clamav/main.cvd /var/lib/clamav/daily.cvd /app/clam/
COPY backend/freshclam.conf /app/
COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt && pip check && python -c "import pyvips; assert pyvips.Image.black(2,2).webpsave_buffer()"
COPY backend/app ./app
COPY --from=frontend-build /build/frontend/dist /app/frontend/dist
RUN useradd --create-home --uid 10001 ppa && chown -R ppa:ppa /app
USER ppa
EXPOSE 10000
CMD ["sh", "-c", "exec python -m uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-10000} --workers 1 --no-proxy-headers --ws-max-size 16384 --no-server-header --no-access-log"]
