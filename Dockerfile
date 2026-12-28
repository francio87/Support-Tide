# 1. build the interface (Node is only needed here). It is the same for Intel and ARM: no need to emulate the other processor
FROM --platform=$BUILDPLATFORM docker.io/library/node:26.15.1-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS ui
WORKDIR /ui
COPY frontend/ ./
# npm gives no error when the download of an optional package fails: only the build notices, so it tries once more.
# In a single step, or an incomplete installation would stay in the cache; node_modules goes away, or it would fill it for nothing.
# The types are not checked here: that is for whoever changes the code.
RUN (npm ci && npx vite build || { npm ci && npx vite build; }) && rm -rf node_modules ~/.npm

# 2. final image: Python only
FROM docker.io/library/python:3.15.3-alpine@sha256:13776e2caf0d34b5e76aedb7cec8682d4912b694e2cfda15ec7391124c1d211b
LABEL org.opencontainers.image.source=https://github.com/francio87/support-tide \
  org.opencontainers.image.licenses=AGPL-3.0-only
WORKDIR /srv
# --chmod: with a strict umask on the build computer, the app, which is not root, could not read its own files
COPY --chmod=755 backend/requirements.txt backend/
# When it is set, Python writes .pyc files based on the content and not on the time: the same at every build
ARG SOURCE_DATE_EPOCH
RUN pip install --no-cache-dir --require-hashes -r backend/requirements.txt
COPY --chmod=755 backend/app backend/app
COPY --chmod=755 backend/scripts backend/scripts
COPY --chmod=755 --from=ui /ui/dist frontend/dist
COPY --chmod=755 LICENSE ./
RUN install -d -o 1000 -g 1000 data
# Where a trial image comes from, such as "main 827acdf": the page shows it after the version. Empty in a release
ARG PREVIEW
ENV PREVIEW=$PREVIEW
USER 1000:1000
WORKDIR /srv/backend
EXPOSE 8000
# Podman keeps it only with `podman build --format docker`: this is why it is in docker/compose.yaml too
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s CMD wget -q -O /dev/null http://127.0.0.1:8000/api/health
# A single worker: the sync with Freshdesk runs inside the process and the database is SQLite.
# The other options, the same as in run.sh: app/connections.py closes the connections of whoever keeps them open without using them.
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
  "--http", "app.connections:Protocol", "--ws", "none", "--no-server-header", "--timeout-graceful-shutdown", "1"]
