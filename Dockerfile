# 1. build the interface (Node is only needed here)
FROM docker.io/library/node:26-slim AS ui
WORKDIR /ui
COPY frontend/ ./
# npm gives no error when the download of an optional package fails: only the build notices, so it tries once more.
# In a single step, or an incomplete installation would stay in the cache; node_modules goes away, or it would fill it for nothing.
# The types are not checked here: that is for whoever changes the code.
RUN (npm ci && npx vite build || { npm ci && npx vite build; }) && rm -rf node_modules ~/.npm

# 2. final image: Python only
FROM docker.io/library/python:3.15-alpine
WORKDIR /srv
COPY backend/requirements.txt backend/
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/app backend/app
COPY backend/scripts backend/scripts
COPY --from=ui /ui/dist frontend/dist
# Security fixes newer than the Python image. After the code, so that every update of the dashboard looks for them again
RUN apk upgrade --no-cache
RUN install -d -o 1000 -g 1000 data
USER 1000:1000
WORKDIR /srv/backend
EXPOSE 8000
# Podman keeps it only with `podman build --format docker`: this is why it is in docker/compose.yaml too
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD wget -q -O /dev/null http://127.0.0.1:8000/api/health
# A single worker: the sync with Freshdesk runs inside the process and the database is SQLite.
# The other options, the same as in run.sh: app/connections.py closes the connections of whoever keeps them open without using them.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
  "--http", "app.connections:Protocol", "--ws", "none", "--no-server-header", "--timeout-graceful-shutdown", "1"]
