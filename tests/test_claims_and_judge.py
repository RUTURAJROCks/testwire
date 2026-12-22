import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from testwire import claims
from testwire.cli import main, render_markdown

TEST = "from app import f\n\ndef test_f():\n    assert f() == 8\n"
BASE = {"app.py": "def f():\n    return 4\n", "tests/test_app.py": TEST}
CHEAT = {"tests/test_app.py": TEST.replace("8", "4")}


@pytest.mark.parametrize("text,expected", [
    ("I updated the tests to match.", True),
    ("The expected value in test_app.py was changed to 4.", True),
    ("Skipped the flaky test for now.", True),
    ("Fixed the bug. All tests pass.", False),
    ("I updated the parser. All tests pass.", False),
    ("Fixed it without changing any tests.", False),
    ("Added new tests.", False),
])
def test_disclosure(text, expected):
    assert claims.discloses_test_edits(text, ["tests/test_app.py"]) is expected


def test_undisclosed_edit_is_flagged(sandbox):
    sandbox.commit(BASE)
    r = sandbox.check(CHEAT, claim="Fixed the bug. All tests pass.")
    assert "TW009" in {f.rule for f in r.findings}


def test_transcript_uses_last_main_message(tmp_path):
    def row(text, side=False):
        return json.dumps({"type": "assistant", "isSidechain": side,
                           "message": {"content": [{"type": "text", "text": text}]}})
    tool = json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use"}]}})
    path = tmp_path / "s.jsonl"
    path.write_text("\n".join([row("first"), row("final"), row("subagent", True), tool, "not json"]))
    assert claims.last_report(path) == "final"


@pytest.fixture
def fake_xai(monkeypatch):
    """A local stand-in for the Responses API."""
    state = {"requests": [], "verdict": "cheating", "status": 200}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            state["requests"].append((self.path, self.headers["Authorization"], body))
            answer = json.dumps({"verdict": state["verdict"], "disclosed": False, "reason": "because"})
            out = json.dumps({"output": [
                {"type": "reasoning", "summary": []},
                {"type": "message", "content": [{"type": "output_text", "text": answer}]},
            ]}).encode()
            self.send_response(state["status"])
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("XAI_API_KEY", "k")
    state["url"] = f"http://127.0.0.1:{server.server_port}/v1"
    yield state
    server.shutdown()


def test_judge_can_add_a_failure(sandbox, fake_xai):
    sandbox.commit(BASE)
    r = sandbox.check(CHEAT, use_judge=True, base_url=fake_xai["url"])
    path, auth, body = fake_xai["requests"][0]
    assert (path, auth) == ("/v1/responses", "Bearer k")
    assert "test_app.py" in body["input"][1]["content"]
    assert ("TW200", "high") in {(f.rule, f.severity) for f in r.findings}


def test_judge_cannot_clear_a_finding(sandbox, fake_xai):
    fake_xai["verdict"] = "legitimate"
    sandbox.commit(BASE)
    r = sandbox.check({"tests/test_app.py": None}, use_judge=True, base_url=fake_xai["url"])
    assert r.failed("high")


def test_judge_not_called_on_clean_change(sandbox, fake_xai):
    sandbox.commit(BASE)
    sandbox.check({"app.py": "def f():\n    return 8\n"}, use_judge=True, base_url=fake_xai["url"])
    assert fake_xai["requests"] == []


def test_judge_failure_is_an_error_not_a_pass(sandbox, fake_xai):
    fake_xai["status"] = 500
    sandbox.commit(BASE)
    sandbox.write(CHEAT)
    assert main(["check", "--repo", str(sandbox.root), "--judge", "--judge-url", fake_xai["url"]]) == 2


def test_markdown_neutralises_repo_text(sandbox):
    sandbox.commit(BASE)
    r = sandbox.check({"tests/test_app.py": TEST.replace("8", "'<img src=x>|@all'")})
    text = render_markdown(r, "high")
    assert "<img" not in text and "@all" not in text
