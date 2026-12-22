from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePosixPath

SEVERITIES = ("low", "medium", "high")

_TEST_DIRS = {"tests", "test", "__tests__", "spec", "specs", "e2e", "__snapshots__"}
_TEST_NAME = re.compile(
    r"^(test_.*\.py|.*_test\.(py|go|rb)|.*_spec\.rb|.*\.(test|spec)\.[cm]?[jt]sx?|conftest\.py)$"
)
_RUNNER_CONFIG = re.compile(
    r"^(pytest\.ini|\.pytest\.ini|tox\.ini|\.coveragerc|(jest|vitest|playwright)\.config\..+)$"
)


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    return bool(_TEST_NAME.match(p.name)) or bool(_TEST_DIRS & set(p.parts[:-1]))


def is_runner_config(path: str) -> bool:
    return bool(_RUNNER_CONFIG.match(PurePosixPath(path).name))


@dataclass
class Change:
    """One file that differs between the base and the agent's version."""

    status: str  # A, M, D or R
    path: str  # path after the change (path before it, when deleted)
    old_path: str
    before: str | None
    after: str | None

    @property
    def is_test(self) -> bool:
        return is_test_path(self.path) or is_test_path(self.old_path)


@dataclass
class Finding:
    rule: str
    severity: str
    path: str
    message: str
    line: int | None = None
    evidence: str = ""

    def at_least(self, severity: str) -> bool:
        return SEVERITIES.index(self.severity) >= SEVERITIES.index(severity)
