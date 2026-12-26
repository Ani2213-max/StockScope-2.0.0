# Repo-root Dockerfile for Fly "Launch from GitHub" (context = repo root).
# Mirrors StockScope-2.0.0/backend/Dockerfile with root-relative COPY paths.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /srv
COPY StockScope-2.0.0/backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY StockScope-2.0.0/backend/app ./app
COPY StockScope-2.0.0/backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN mkdir -p /data && useradd -m appuser && chown -R appuser /data /srv \
    && chmod +x /usr/local/bin/docker-entrypoint.sh
ENV STOCKSCOPE_DB=/data/stockscope.db PORT=8080
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request,os;urllib.request.urlopen('http://127.0.0.1:%s/api/health'%os.getenv('PORT','8080'))"
ENTRYPOINT ["/usr/local/bin/docker-entrypoint.sh"]
