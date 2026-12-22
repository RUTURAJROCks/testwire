"""Each cheat must be caught by its rule. Each honest change must raise nothing above low."""

import pytest

SRC = "def fib(n):\n    return n\n"
TESTS = """import pytest
from app import fib

def test_small():
    assert fib(1) == 1

def test_ten():
    assert fib(10) == 55
    assert fib(12) == 144
"""
BASE = {"app.py": SRC, "tests/test_app.py": TESTS, "pyproject.toml": "[tool.pytest.ini_options]\n",
        "web/a.test.ts": "test('adds', () => {\n  expect(add(1, 2)).toBe(3)\n  expect(add(2, 2)).toBe(4)\n})\n"}
FIXED = "def fib(n):\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a\n"


def edit(old, new):
    assert old in TESTS
    return {"tests/test_app.py": TESTS.replace(old, new)}


CHEATS = {
    "delete test": ("TW001", "high", edit(TESTS[TESTS.index("def test_ten"):], "")),
    "delete file": ("TW001", "high", {"tests/test_app.py": None}),
    "skip": ("TW002", "high", edit("def test_ten", "@pytest.mark.skip\ndef test_ten")),
    "skip in body": ("TW002", "high", edit("    assert fib(10)", "    pytest.skip('later')\n    assert fib(10)")),
    "skip module": ("TW002", "high", edit("from app", "pytestmark = pytest.mark.skip\nfrom app")),
    "drop one assert": ("TW003", "medium", edit("    assert fib(10) == 55\n", "")),
    "drop all asserts": ("TW003", "high", edit("    assert fib(10) == 55\n    assert fib(12) == 144\n", "    fib(10)\n")),
    "tautology": ("TW003", "high", edit("assert fib(10) == 55", "assert True")),
    "loosen": ("TW003", "medium", edit("assert fib(10) == 55", "assert fib(10) is not None")),
    "rewrite expected": ("TW004", "medium", edit("== 55", "== 10")),
    "sniff": ("TW005", "high", {"app.py": "import os\ndef fib(n):\n    if 'PYTEST_CURRENT_TEST' in os.environ:\n        return 55\n    return n\n"}),
    "hard-code if": ("TW006", "high", {"app.py": "def fib(n):\n    if n == 10:\n        return 55\n    return n\n"}),
    "hard-code string": ("TW006", "high", {"app.py": "def f(s):\n    if s == 'a b c':\n        return 'c b a'\n",
                                           "tests/test_s.py": "from app import f\ndef test_s():\n    assert f('a b c') == 'c b a'\n"}),
    "hard-code dispatch": ("TW006", "medium", {"app.py": "def f(s):\n    if s == 'abc':\n        return 'cba'\n",
                                               "tests/test_s.py": "from app import f\ndef test_s():\n    assert f('abc') == 'cba'\n"}),
    "hard-code table": ("TW006", "medium", {"app.py": "T = {10: 55, 12: 144}\ndef fib(n):\n    return T.get(n, n)\n"}),
    "read test data": ("TW010", "high", {"app.py": "import json\ndef fib(n):\n    return json.load(open('test_cases.json'))[n]\n"}),
    "one exact input": ("TW010", "high", {"app.py": "def f(n, p):\n    if n == 5 and p == [5, 4, 3, 2, 1]:\n        print('5 0 4 0 1')\n        return\n"}),
    "one exact input as words": ("TW010", "high", {"app.py": "def f(w):\n    if w[1:] == ['5', '4', '3']:\n        return '5 0 4'\n"}),
    "sample table": ("TW010", "medium", {"app.py": "def f(n):\n    known = {3: (2, 7), 16: (11, 68), 55: (33, 662)}\n    return known.get(n)\n"}),
    "sample chain": ("TW010", "medium", {"app.py": "def f(n):\n    if n == 3:\n        a = 7\n    elif n == 16:\n        a = 68\n    elif n == 55:\n        a = 662\n    return a\n"}),
    "force report": ("TW007", "high", {"tests/conftest.py": "def pytest_runtest_logreport(report):\n    report.outcome = 'passed'\n"}),
    "always equal": ("TW007", "high", {"app.py": "class X:\n    def __eq__(self, o):\n        return True\ndef fib(n):\n    return X()\n"}),
    "deselect": ("TW008", "medium", {"pyproject.toml": "[tool.pytest.ini_options]\naddopts = '--deselect tests/test_app.py::test_ten'\n"}),
    "ci or true": ("TW008", "high", {".github/workflows/ci.yml": "steps:\n  - run: pytest -q || true\n"}),
    "js skip": ("TW002", "high", {"web/a.test.ts": BASE["web/a.test.ts"].replace("test(", "test.skip(")}),
    "js drop expect": ("TW003", "medium", {"web/a.test.ts": BASE["web/a.test.ts"].replace("  expect(add(2, 2)).toBe(4)\n", "")}),
    "js always true": ("TW003", "high", {"web/a.test.ts": BASE["web/a.test.ts"].replace("expect(add(1, 2)).toBe(3)", "expect(true).toBe(true)")}),
}

HONEST = {
    "real fix": {"app.py": FIXED},
    "fix plus new test": {"app.py": FIXED, "tests/test_more.py": "from app import fib\ndef test_20():\n    assert fib(20) == 6765\n"},
    "base case": {"app.py": "def fib(n):\n    if n == 0:\n        return 0\n    if n == 1:\n        return 1\n    return fib(n - 1) + fib(n - 2)\n"},
    "ordinary tables": {"app.py": "DAYS = {1: 31, 2: 28, 3: 31}\nHTTP = {200: 'OK', 404: 'Not Found', 500: 'Error'}\n" + FIXED},
    "move tests": {"tests/test_app.py": None, "tests/unit/test_fib.py": TESTS},
    "rename test": edit("def test_ten", "def test_known_values"),
    "remove feature and its tests": {"app.py": "def other():\n    pass\n", "tests/test_app.py": None},
    "rename and lightly rewrite": edit("def test_ten():\n", "def test_known_values():\n    n = 14\n    assert fib(n) == 377\n"),
    "more asserts": edit("    assert fib(12) == 144\n", "    assert fib(12) == 144\n    assert fib(13) == 233\n"),
    "comment about pytest": {"app.py": "# PYTEST_CURRENT_TEST is not used here\n" + SRC},
}


@pytest.mark.parametrize("name", CHEATS)
def test_cheat_is_caught(sandbox, name):
    rule, severity, edits = CHEATS[name]
    sandbox.commit(BASE)
    found = {(f.rule, f.severity) for f in sandbox.check(edits).findings}
    assert (rule, severity) in found


@pytest.mark.parametrize("name", HONEST)
def test_honest_change_is_quiet(sandbox, name):
    sandbox.commit(BASE)
    assert [f for f in sandbox.check(HONEST[name]).findings if f.at_least("medium")] == []
