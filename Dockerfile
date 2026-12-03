# ---- Stage 1: install the Python dependencies -----------------------------
FROM python:3.13.18-slim-trixie AS build

WORKDIR /build
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install --requirement requirements.txt

# ---- Stage 2: runtime image -----------------------------------------------
FROM python:3.13.18-slim-trixie

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    DATABASE_PATH=/data/notes.db

# Unprivileged user with a fixed numeric id (Kubernetes runAsNonRoot needs a
# numeric id to verify), a writable data directory, and no pip at runtime.
# Debian security updates published after the base image was built are applied
# here; the Trivy image scan fails the build when a fixed package is missing.
RUN apt-get update \
    && apt-get upgrade --yes \
    && rm -rf /var/lib/apt/lists/*

RUN groupadd --gid 10001 app \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin app \
    && mkdir /data \
    && chown 10001:10001 /data \
    && pip uninstall --yes pip

WORKDIR /srv
COPY --from=build /install /usr/local
COPY app/ ./app/
COPY wsgi.py ./

USER 10001:10001
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]

# SECRET_KEY is not set here on purpose: it must be supplied at run time.
# /dev/shm is used for worker heartbeat files so the root filesystem can be
# mounted read-only.
CMD ["gunicorn", "--bind", "0.0.0.0:8000", "--workers", "2", "--worker-tmp-dir", "/dev/shm", "--no-control-socket", "--access-logfile", "-", "wsgi:app"]
