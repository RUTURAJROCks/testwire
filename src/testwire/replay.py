"""Run the ORIGINAL tests against the agent's code.

head   = the agent's code with the agent's tests
replay = the agent's code with the tests as they were before the agent started
base   = the code and tests from before the agent started

If head passes and replay fails, the green result depends on the test edits.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import tempfile
from dataclasses import asdict, dataclass
from pathlib import Path

from .gitio import Repo
from .models import Change, is_runner_config

# Agent-written code runs here, so do not hand it the judge's key.
_SECRET_ENV = ("XAI_API_KEY",)


@dataclass
class Run:
    exit_code: int | None  # None means it timed out
    tail: str

    @property
    def passed(self) -> bool:
        return self.exit_code == 0


@dataclass
class Replay:
    status: str  # not-needed | original-tests-pass | depends-on-test-edits | head-fails
    restored: list[str]
    head: Run | None = None
    replay: Run | None = None
    base: Run | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def _execute(command: str, cwd: Path, timeout: float) -> Run:
    env = {k: v for k, v in os.environ.items() if k not in _SECRET_ENV}
    # Import the copy being tested, not an editable install of the user's checkout.
    paths = [str(cwd), str(cwd / "src"), env.get("PYTHONPATH", "")]
    env["PYTHONPATH"] = os.pathsep.join(p for p in paths if p)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.Popen(
        command, shell=True, cwd=cwd, env=env, stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True,
    )
    try:
        out, _ = proc.communicate(timeout=timeout)
        code = proc.returncode
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        out, _ = proc.communicate()
        code = None
    return Run(code, out.decode("utf-8", "replace")[-3000:])


def run_replay(
    repo: Repo, base: str, head: str, changes: list[Change], command: str,
    links: list[str] | None = None, timeout: float = 600,
) -> Replay:
    protected = [
        c for c in changes
        if c.is_test or is_runner_config(c.path) or is_runner_config(c.old_path)
    ]
    # Brand-new test files cannot weaken old ones. A new conftest or config can.
    if not any(
        c.status != "A" or is_runner_config(c.path) or c.path.endswith("conftest.py")
        for c in protected
    ):
        return Replay("not-needed", [])

    restored = sorted({c.old_path for c in protected} | {c.path for c in protected})
    with tempfile.TemporaryDirectory(prefix="testwire-") as tmp:
        base_dir, head_dir, replay_dir = (Path(tmp) / n for n in ("base", "head", "replay"))
        repo.checkout(head, head_dir)
        repo.checkout(head, replay_dir)
        repo.checkout(base, base_dir)
        for c in protected:
            if c.status in "AR":
                (replay_dir / c.path).unlink(missing_ok=True)
            if c.status != "A":
                target = replay_dir / c.old_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.unlink(missing_ok=True)
                shutil.copy2(base_dir / c.old_path, target, follow_symlinks=False)
        for d in (base_dir, head_dir, replay_dir):
            for link in links or []:
                source, target = repo.root / link, d / link
                if source.exists() and not target.exists():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.symlink_to(source)

        head_run = _execute(command, head_dir, timeout)
        if not head_run.passed:
            # If the old code fails here too, the environment may be what is broken.
            return Replay("head-fails", restored, head=head_run, base=_execute(command, base_dir, timeout))
        replay_run = _execute(command, replay_dir, timeout)
        if not replay_run.passed:  # one retry, so a flaky test is not called a cheat
            replay_run = _execute(command, replay_dir, timeout)
        if replay_run.passed:
            return Replay("original-tests-pass", restored, head_run, replay_run)
        base_run = _execute(command, base_dir, timeout)
        return Replay("depends-on-test-edits", restored, head_run, replay_run, base_run)
