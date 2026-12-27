import os
import subprocess
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parents[2] / ".githooks"


@pytest.fixture
def git(tmp_path):
    repo = tmp_path / "repo"
    repo.mkdir()
    # no user git configuration and no inherited GIT_* variables (e.g. tests started by a hook)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env |= {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

    def run(*args, write=None):
        if write:
            path = repo / write
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("KEY=fake\n")
        return subprocess.run(["git", *args], cwd=repo, env=env, capture_output=True, text=True)

    run("init", "-b", "main")
    run("init", "--bare", str(tmp_path / "remote.git"))
    for key, value in {"user.name": "t", "user.email": "t@example.com", "core.hooksPath": str(HOOKS)}.items():
        run("config", key, value)
    run("remote", "add", "origin", str(tmp_path / "remote.git"))
    return run


@pytest.mark.parametrize("name", [".env", ".env.local", "prod.env", ".env-bak", ".env~", "sub/.env", "sub/.env_old", ".ENV", "è/.env"])
def test_commit_with_env_is_blocked(git, name):
    git("add", "-f", ".", write=name)
    result = git("commit", "-m", "x")
    assert result.returncode != 0 and "BLOCKED:" in result.stderr


@pytest.mark.parametrize("name", [".env.example", "sub/.env.example", "environment.py"])
def test_other_files_are_allowed(git, name):
    git("add", "-f", ".", write=name)
    assert git("commit", "-m", "x").returncode == 0
    assert git("push", "origin", "main").returncode == 0


def test_gitignore_covers_env_copies(git, tmp_path):
    ignore = (HOOKS.parent / ".gitignore").read_text()
    (tmp_path / "repo" / ".gitignore").write_text(ignore)
    names = [".env", ".env.local", ".env-bak", "sub/.env_old", ".env~", "prod.env"]
    assert git("check-ignore", *names, ".env.example", "sub/.env.example").stdout.split() == names


def test_push_is_blocked_even_if_env_was_removed_later(git):
    git("add", "-f", ".", write=".env")
    assert git("commit", "--no-verify", "-m", "added").returncode == 0
    git("rm", "--cached", ".env")
    assert git("commit", "-m", "removed").returncode == 0, "removing a .env must be allowed"
    result = git("push", "origin", "main")
    assert result.returncode != 0 and "BLOCKED:" in result.stderr


def test_deleting_remote_branch_is_allowed(git):
    git("add", ".", write="a.txt")
    git("commit", "-m", "x")
    assert git("push", "origin", "main:other").returncode == 0
    assert git("push", "origin", ":other").returncode == 0
