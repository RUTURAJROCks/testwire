import os
import subprocess
from pathlib import Path

import pytest

from testwire.check import check
from testwire.gitio import Repo


class Sandbox:
    """A throwaway repo: write the base, commit, then write the agent's edits."""

    def __init__(self, root: Path):
        self.root = root
        self.git("init", "-q")

    def git(self, *args):
        env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull}
        for who in ("AUTHOR", "COMMITTER"):
            env |= {f"GIT_{who}_NAME": "t", f"GIT_{who}_EMAIL": "t@example.com"}
        return subprocess.run(["git", *args], cwd=self.root, env=env, check=True, capture_output=True, text=True).stdout

    def write(self, files):
        for name, text in files.items():
            path = self.root / name
            if text is None:
                path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)

    def commit(self, files, message="base"):
        self.write(files)
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def check(self, edits, **kw):
        self.write(edits)
        repo = Repo(str(self.root))
        return check(repo, repo.commit("HEAD"), repo.worktree_snapshot(), **kw)


@pytest.fixture
def sandbox(tmp_path):
    return Sandbox(tmp_path)
