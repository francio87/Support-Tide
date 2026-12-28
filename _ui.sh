# Used by run.sh and when the Dev Container is created: builds the interface if it is missing or its source has changed.
set -euo pipefail
cd "$(dirname "$0")"
ui=frontend/dist/index.html
packages() { npm --prefix frontend ci --no-audit --no-fund; }
build() { npm --prefix frontend run build; }
if ! command -v npm >/dev/null; then
  [ -f "$ui" ] || echo "WARNING: npm is missing, the interface cannot be built. Install Node 26 LTS or use the container (README)."
elif [ ! -f "$ui" ] || [ -n "$(find frontend -path frontend/node_modules -prune -o -path frontend/dist -prune -o -type f -newer "$ui" -print | head -n 1)" ]; then
  echo "Building the interface ..."
  { [ frontend/node_modules/.package-lock.json -nt frontend/package-lock.json ] || packages; } && build || {
    # npm gives no error when the download of an optional package fails, e.g. the part of Vite made for this system: only the build notices
    echo "The build failed. Installing the packages again, in case a download was incomplete, and trying once more ..."
    packages && build
  } || {
    echo "ERROR: the interface was not built, the reason is above. If it is about the network or a missing package, it is enough to try again:"
    echo "  ./run.sh, or with the Dev Container: dc stop && dc up"
    exit 1
  }
fi
