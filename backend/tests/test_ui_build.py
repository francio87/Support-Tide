import os
import shutil
import subprocess
from pathlib import Path

import pytest

NPM = """#!/bin/sh
echo "$3" >> calls
case "$3" in
  ci) mkdir -p frontend/node_modules && touch frontend/node_modules/.package-lock.json ;;
  run) [ "$(grep -c ci calls)" -ge "$GOOD_INSTALL" ] && mkdir -p frontend/dist && touch frontend/dist/index.html ;;
esac
"""


@pytest.mark.parametrize("good_install, calls, code", [
    (1, "ci run", 0),
    (2, "ci run ci run", 0),    # the first installation was incomplete and npm did not say so
    (3, "ci run ci run", 1),
])
def test_failed_build_installs_the_packages_again_once(tmp_path, good_install, calls, code):
    shutil.copy(Path(__file__).resolve().parents[2] / "_ui.sh", tmp_path)
    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend/package-lock.json").touch()
    os.utime(tmp_path / "frontend/package-lock.json", (0, 0))
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin/npm").write_text(NPM)
    (tmp_path / "bin/npm").chmod(0o755)
    env = {**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}", "GOOD_INSTALL": str(good_install)}

    # sourced, like in run.sh: after a failure the server must not start
    result = subprocess.run(["bash", "-c", "source ./_ui.sh; echo started"], cwd=tmp_path, env=env, capture_output=True, text=True)
    assert (tmp_path / "calls").read_text().split() == calls.split()
    assert result.returncode == code and ("started" in result.stdout) == (code == 0)
    assert ("the interface was not built" in result.stdout) == (code != 0)
    if code == 0:
        subprocess.run(["bash", "_ui.sh"], cwd=tmp_path, env=env, check=True)
        assert (tmp_path / "calls").read_text().split() == calls.split()    # nothing has changed: nothing to do
