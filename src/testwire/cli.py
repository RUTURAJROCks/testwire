from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, claims, judge
from .check import Report, check
from .gitio import GitError, Repo
from .rules import RULES

_REPLAY_TEXT = {
    "not-needed": "not needed, no existing tests or test config were changed",
    "original-tests-pass": "the original tests still pass on the new code",
    "depends-on-test-edits": "the original tests FAIL on the new code",
    "head-fails": "could not compare, the submitted code fails its own tests",
}


def render_text(report: Report, fail_on: str) -> str:
    out = []
    for f in report.findings:
        where = f"{f.path}:{f.line}" if f.line else f.path
        out.append(f"{f.severity.upper():<6} {f.rule}  {where or '-'}\n       {f.message}")
        if f.evidence:
            out.append(f"       > {f.evidence}")
    if report.replay:
        out.append(f"replay: {_REPLAY_TEXT[report.replay.status]}")
        failing = report.replay.replay or report.replay.head
        if failing and not failing.passed:
            out.extend("  | " + line for line in failing.tail.strip().splitlines()[-12:])
    if report.judge:
        out.append(f"judge ({report.judge['model']}): {report.judge['verdict']}. {report.judge['reason']}")
    out.extend(f"note: {n}" for n in report.notes)
    verdict = "FAIL" if report.failed(fail_on) else "ok"
    out.append(f"testwire: {verdict}, {len(report.findings)} finding(s) in {report.files_changed} changed file(s)")
    return "\n".join(out)


def _cell(text: str) -> str:
    # Repo content ends up in a PR summary, so keep it from becoming markup.
    for a, b in (("&", "&amp;"), ("<", "&lt;"), ("|", "&#124;"), ("`", "'"), ("@", "&#64;"), ("\n", " ")):
        text = text.replace(a, b)
    return text.replace("[", "&#91;")


def render_markdown(report: Report, fail_on: str) -> str:
    out = [f"### testwire: {'failed' if report.failed(fail_on) else 'ok'}", ""]
    if report.replay:
        out += [f"**Replay:** {_REPLAY_TEXT[report.replay.status]}", ""]
    if report.findings:
        out += ["| Severity | Rule | Where | What |", "|---|---|---|---|"]
        for f in report.findings:
            where = f"{f.path}:{f.line}" if f.line else f.path
            what = f.message + (f" ({f.evidence})" if f.evidence else "")
            out.append(f"| {f.severity} | {f.rule} | {_cell(where)} | {_cell(what)} |")
    else:
        out.append("Nothing flagged.")
    if report.judge:
        out += ["", f"**Judge ({_cell(report.judge['model'])}):** {report.judge['verdict']}. "
                    f"{_cell(report.judge['reason'])}"]
    return "\n".join(out)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="testwire", description="Check whether an agent's passing tests depend on the tests it edited."
    )
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("rules", help="list the rules")
    c = sub.add_parser("check", help="check a change")
    c.add_argument("--repo", default=".")
    c.add_argument("--base", default="HEAD", help="where the agent started (default: HEAD)")
    c.add_argument("--head", help="the agent's commit (default: the working directory)")
    c.add_argument("--replay", metavar="CMD",
                   help="test command; also runs the original tests on the new code. This executes the code")
    c.add_argument("--link", action="append", default=[], metavar="PATH",
                   help="ignored path the tests need, such as node_modules or .venv (repeatable)")
    c.add_argument("--timeout", type=float, default=600, help="seconds per test run")
    claim = c.add_mutually_exclusive_group()
    claim.add_argument("--transcript", type=Path, help="Claude Code session .jsonl; its last message is the report")
    claim.add_argument("--claim", type=Path, help="text file with the agent's report")
    c.add_argument("--judge", action="store_true",
                   help="ask an LLM about flagged changes. This sends the diff to the API")
    c.add_argument("--judge-model", default=judge.DEFAULT_MODEL)
    c.add_argument("--judge-url", default=judge.DEFAULT_URL)
    c.add_argument("--fail-on", choices=["low", "medium", "high"], default="high")
    c.add_argument("--format", choices=["text", "json", "markdown"], default="text")
    return p


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    if args.cmd == "rules":
        print("\n".join(f"{k}  {v}" for k, v in RULES.items()))
        return 0
    try:
        repo = Repo(args.repo)
        tip = repo.commit(args.head or "HEAD")
        base = repo.merge_base(repo.commit(args.base), tip)
        head = tip if args.head else repo.worktree_snapshot()
        if args.transcript:
            claim = claims.last_report(args.transcript)
        elif args.claim:
            claim = args.claim.read_text("utf-8", "replace")
        else:
            claim = repo.messages(base, tip)
        report = check(
            repo, base, head, claim, args.replay, args.link, args.timeout,
            args.judge, args.judge_model, args.judge_url,
        )
    except (GitError, judge.JudgeError, OSError) as e:
        print(f"testwire: {e}", file=sys.stderr)
        return 2
    if args.format == "json":
        print(json.dumps({"failed": report.failed(args.fail_on), **report.to_dict()}, indent=2))
    else:
        print((render_markdown if args.format == "markdown" else render_text)(report, args.fail_on))
    return 1 if report.failed(args.fail_on) else 0
