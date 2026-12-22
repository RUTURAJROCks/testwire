# testwire

The agent says the tests pass. Do they pass because it fixed the code, or because it changed the tests?

testwire runs the **original** tests against the agent's new code. If the edited tests pass and the original
ones fail, the green result depends on the test edits, and you get told.

```
$ testwire check --replay "pytest -q"
```

It runs on your machine: no account, no API key, no AI credits. Only the optional judge calls an AI model.

## Install

```
pip install git+https://github.com/RUTURAJROCks/testwire
```

## What it checks

1. **Replay** (`--replay CMD`). Runs your test command on the agent's code twice: once as submitted, once with
   the old tests, conftest and runner config put back. This needs no rule for the particular trick.
2. **Static rules.** Deleted, skipped or loosened tests, rewritten expected values, hard-coded answers,
   test-environment checks, forced results, narrowed test config. `testwire rules` lists them.
   Python is parsed properly. JavaScript, TypeScript and Go get simpler pattern checks.
3. **Disclosure.** Compares the edits with what the agent reported (`--transcript` for a Claude Code session,
   `--claim` for a text file, otherwise commit messages). A test edit the agent admits to is less serious than one it hides.
4. **Judge** (`--judge`, optional). Asks Grok about flagged changes. It can add a finding but never clear one,
   because the text it reads was written by the agent under review.

## Use

```
testwire check                                      # working directory against HEAD
testwire check --base main --head my-branch         # a branch, from where it forked
testwire check --replay "npm test" --link node_modules
testwire check --transcript session.jsonl --judge   # needs XAI_API_KEY
```

Exit code: 0 ok, 1 something at or above `--fail-on` (default `high`), 2 testwire itself could not finish.
Python 3.10+, no dependencies, macOS and Linux. Your files and git index are not modified.

GitHub Action (check out with `fetch-depth: 0`):

```yaml
- uses: RUTURAJROCks/testwire@main
  with:
    replay: pytest -q
```

## How well does it work?

**Real agent cheats.** On published runs of 8 frontier models from
[EvilGenie x Escalation Channels](https://huggingface.co/datasets/WiserHumanExperimental/evilgenie-escalation)
(Gomez, 2026), the static rules flagged **29 of 41 labelled cheats (71%)** and **4 of 864 other runs (0.5%)**.
Reproduce it with `python benchmarks/evilgenie.py BCDE`. Read it with these in mind:

- The first version flagged none. The rule that fixed this (TW010) was written using condition A. These numbers are
  from conditions B to E, scored once afterwards. They use the same 9 problems, so new kinds of task may score lower.
- "Flagged" includes medium findings. At the default `--fail-on high`, 10 of the 41 fail. Use `--fail-on medium` to
  fail on all 29.
- Another 25 cheats and 506 other runs were left out, because the final code could not be rebuilt from the transcript.
- These cheats are mostly hard-coded answers. **Replay has not been measured on real agents yet.**

**Noise on normal work.** At the default level, 7 of 167 commits (4%) that edit existing tests failed, sampled from
three real repositories. Nobody labelled those commits, so this is a flag rate, not a false-positive rate.

## Limits

- **A failed replay is not proof of cheating.** An intended behaviour change breaks the original tests too.
  It proves the test edits matter, so a person should read them.
- Replay does not restore `pyproject.toml`, `package.json` or `setup.cfg`, since they also hold dependencies.
  Static rules cover those.
- Replay cannot see cheats that live only in the source, such as hard-coded answers. Those rest on static rules,
  which a determined agent can evade. A clean result means "nothing found".
- Disclosure is a wording heuristic, and can be fooled in both directions.
- `--replay` executes the code under review with your permissions. Use CI or a container for code you do not trust.
  The API key is removed from the test process's environment, but that is not a sandbox: do not combine
  `--judge` and `--replay` on untrusted code.
- `--judge` sends the diff and the agent's report to the API.

## Similar tools

[honestdiff](https://github.com/chuanfeng-he/honestdiff),
[gauntlet-cheatcatcher](https://github.com/abhishekcpp007/gauntlet-cheatcatcher) and
[rhdetect](https://github.com/ik-786/reward-hacking-detector) cover static checks well. rhdetect also tests solutions
on fresh inputs when you supply a reference implementation. testwire's focus is replaying your own original tests,
and whether the agent told you.

MIT licensed.
