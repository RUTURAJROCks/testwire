"""Read-only access to a git repository. Never touches the user's index or files."""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path

from .models import Change


class GitError(RuntimeError):
    pass


class Repo:
    def __init__(self, path: str = "."):
        self.root = Path(path).resolve()
        self.root = Path(self.git("rev-parse", "--show-toplevel").strip())

    def _run(self, *args: str, index: str | None = None) -> bytes:
        env = dict(os.environ)
        if index:
            env["GIT_INDEX_FILE"] = index
        p = subprocess.run(
            ["git", "-c", "core.quotepath=off", *args], cwd=self.root, env=env, capture_output=True
        )
        if p.returncode:
            raise GitError(f"git {args[0]}: {p.stderr.decode(errors='replace').strip()}")
        return p.stdout

    def git(self, *args: str, index: str | None = None) -> str:
        return self._run(*args, index=index).decode("utf-8", "replace")

    def commit(self, ref: str) -> str:
        return self.git("rev-parse", "--verify", "--end-of-options", f"{ref}^{{commit}}").strip()

    def merge_base(self, a: str, b: str) -> str:
        return self.git("merge-base", a, b).strip()

    def worktree_snapshot(self) -> str:
        """Tree id of the working directory, including untracked, non-ignored files."""
        with tempfile.TemporaryDirectory() as tmp:
            index = str(Path(tmp) / "index")
            self.git("read-tree", "HEAD", index=index)
            self.git("add", "-A", index=index)
            return self.git("write-tree", index=index).strip()

    def checkout(self, tree: str, dest: Path) -> None:
        """Write every file of a tree into dest, without creating a git worktree."""
        dest.mkdir(parents=True)
        with tempfile.TemporaryDirectory() as tmp:
            index = str(Path(tmp) / "index")
            self.git("read-tree", tree, index=index)
            self.git("checkout-index", "-a", "-f", f"--prefix={dest}/", index=index)

    def show(self, tree: str, path: str) -> str | None:
        raw = self._run("cat-file", "blob", f"{tree}:{path}")
        return None if b"\0" in raw[:8000] else raw.decode("utf-8", "replace")

    def files(self, tree: str) -> list[str]:
        return [f for f in self.git("ls-tree", "-r", "-z", "--name-only", tree).split("\0") if f]

    def messages(self, base: str, head: str) -> str:
        return self.git("log", "--format=%B", f"{base}..{head}").strip()

    def diff(self, base: str, head: str, paths: list[str]) -> str:
        return self.git("diff", "--no-ext-diff", "--no-color", "-M", base, head, "--", *paths)

    def changes(self, base: str, head: str) -> list[Change]:
        # --raw gives file modes, which lets us step over submodules.
        parts = self.git("diff", "--raw", "--no-abbrev", "-z", "-M", base, head).split("\0")
        out, i = [], 0
        while i < len(parts) and parts[i]:
            old_mode, new_mode, _, _, status = parts[i].lstrip(":").split()
            status = status[0]
            old = parts[i + 1]
            renamed = status in "RC"
            new = parts[i + 2] if renamed else old
            i += 3 if renamed else 2
            if "160000" in (old_mode, new_mode):
                continue
            if status == "C":
                status, old = "A", new
            out.append(
                Change(
                    status=status if status in "AMDR" else "M",
                    path=new,
                    old_path=old,
                    before=None if status == "A" else self.show(base, old),
                    after=None if status == "D" else self.show(head, new),
                )
            )
        return out
