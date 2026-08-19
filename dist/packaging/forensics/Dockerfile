# Mercury forensic-capture reference ingest server (slice 2 tooling; source-only module component).
# Portable container for a self-hosted, on-network ingest store (NAS / small Linux box). Stdlib-only
# python, so the image is tiny and has no third-party supply chain.
FROM python:3.12-slim

# non-root runtime
RUN useradd --system --uid 10001 --create-home mercury
WORKDIR /app
COPY ingest-server.py /app/ingest-server.py

# persistent corpus lives here; mount a NAS volume onto it (see docker-compose.yml / DEPLOY.md)
ENV MERCURY_INGEST_STORE=/data \
    MERCURY_INGEST_HOST=0.0.0.0 \
    MERCURY_INGEST_PORT=8787
RUN mkdir -p /data && chown -R mercury:mercury /data /app
USER mercury
VOLUME ["/data"]
EXPOSE 8787

# lightweight liveness probe against the server's own /healthz
HEALTHCHECK --interval=30s --timeout=5s --retries=3 \
  CMD python3 -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8787/healthz',timeout=3).status==200 else 1)" || exit 1

ENTRYPOINT ["python3", "/app/ingest-server.py"]
