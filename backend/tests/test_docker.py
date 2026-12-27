"""Each compose file in docker/ is complete on its own: the part of the dashboard is repeated, and must stay the same.
So are the options of the server, in run.sh and in the Dockerfile."""
import re
from pathlib import Path

DOCKER = Path(__file__).parents[2] / "docker"
PORT = '    ports:\n      - "127.0.0.1:${PORT:-8000}:8000"\n'  # only for a proxy that is already on the server


def dashboard(name: str) -> str:
    text = (DOCKER / name).read_text()
    return re.search(r"^  app:\n(?:    .*\n)+", text, re.M)[0] + text[text.index("\nnetworks:\n"):]


def test_the_dashboard_is_the_same_in_every_compose_file():
    alone = dashboard("compose.yaml")
    assert PORT in alone
    for name in ("compose.nginx.yaml", "compose.traefik.yaml"):
        assert dashboard(name) == alone.replace(PORT, ""), name


def test_the_server_always_starts_with_our_limits_on_the_connections():
    for name in ("run.sh", "Dockerfile"):
        text = re.sub(r'[",\\\s]+', " ", (DOCKER.parent / name).read_text())
        assert "--http app.connections:Protocol --ws none --no-server-header --timeout-graceful-shutdown 1" in text, name
