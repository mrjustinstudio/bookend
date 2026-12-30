# --- web UI build (plain JS/CSS output) ---
# No --platform flag: Synology's Container Manager uses the classic builder,
# which can't read $BUILDPLATFORM.
# Node 26 (the current LTS, npm 11): package-lock.json is written by npm 11, and npm 10 reads
# optional peer packages differently, so `npm ci` needs the same major.
FROM node:26-alpine AS frontend
WORKDIR /app/frontend
# npm ci installs exactly what package-lock.json lists (what CI tested).
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# --- server ---
FROM python:3.15-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY backend/pyproject.toml ./
COPY backend/bookend ./bookend
COPY --from=frontend /app/backend/bookend/static ./bookend/static
# pip is only needed to install Bookend. It carries an old copy of part of
# setuptools (70.3.0, CVE-2025-47273), so it leaves the image afterwards, with
# the copy of pip Python keeps for ensurepip; nothing at run time uses either.
RUN pip install . \
 && python -m pip uninstall --yes pip \
 && rm -rf /usr/local/lib/python3*/ensurepip/_bundled \
 && ! python -c "import pip" 2>/dev/null

# Bookend runs as PUID:PGID (default 1000:1000), not root, like the *arr images: the
# entrypoint hands the data folder to that user once, then switches to it
# (backend/bookend/container.py). PUID=0 keeps running as root.
ENV BOOKEND_DATA_DIR=/data PUID=1000 PGID=1000 UMASK=022
VOLUME ["/data"]
EXPOSE 7990

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD python -c "import urllib.request,sys; \
sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:7990/api/system/health', timeout=4).status == 200 else 1)"

# Reviewed (Semgrep missing-user): there is no USER line on purpose. The entrypoint gives
# /data to PUID:PGID and drops to them before the server or any command runs
# (backend/bookend/container.py), the way the *arr images do. It stays root only if
# someone sets PUID=0 themselves.
# nosemgrep: dockerfile.security.missing-user-entrypoint.missing-user-entrypoint
ENTRYPOINT ["python", "-m", "bookend.container"]
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["bookend"]
