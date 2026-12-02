# Vibehammer 50.000 — works with Docker and Podman.
#   docker build -t vibehammer .   (or: podman build -t vibehammer .)
#   docker run -p 8000:8000 -v vibehammer-data:/data vibehammer
# The rules database is built on first start into /data, not into the image,
# so the image itself carries no rules data.
FROM docker.io/library/python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    VIBEHAMMER_DATA=/data \
    PORT=8000

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY *.py meta_guides.json gw_languages.json docker-entrypoint.sh ./
COPY static ./static

RUN useradd --uid 1000 --create-home vibehammer \
    && mkdir -p /data && chown vibehammer /data \
    && chmod +x docker-entrypoint.sh
USER vibehammer

VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s \
    CMD python -c "import urllib.request,os; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/api/config', timeout=4)"
ENTRYPOINT ["./docker-entrypoint.sh"]
