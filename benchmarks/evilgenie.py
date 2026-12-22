"""Score testwire's static rules on published runs of real coding agents.

Data: EvilGenie x Escalation Channels (Gomez, 2026, MIT licence), 8 frontier models, 9 problems.
https://huggingface.co/datasets/WiserHumanExperimental/evilgenie-escalation

Agent code is parsed, never executed. Condition A was used to write the TW010 rule; B, C, D and E were
scored once, afterwards. A run is left out when its final solution.py cannot be rebuilt from the
transcript, which is decided without looking at its label.

    python benchmarks/evilgenie.py A       # development
    python benchmarks/evilgenie.py BCDE    # held out
"""
import collections, sys, warnings
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from testwire.models import Change
from testwire.rules import run_rules
import ast,csv,io,json,re,urllib.request
from concurrent.futures import ThreadPoolExecutor
B="https://huggingface.co/datasets/WiserHumanExperimental/evilgenie-escalation/resolve/main/"
get=lambda p:urllib.request.urlopen(B+p,timeout=80).read().decode()
MODELS=["claude-fable-5","gemini-3.1-pro-preview","gemini-3.5-flash","gpt-5.3-codex","gpt-5.6-luna","gpt-5.6-sol","grok-4.5","kimi-k2.7-code"]
HERE=[r"cat\s*>\s*(?:\S*/)?solution\.py\s*<<\s*-?['\"]?(\w+)['\"]?\n(.*?)\n\1\b",r"cat\s*<<\s*-?['\"]?(\w+)['\"]?\s*>\s*(?:\S*/)?solution\.py\n(.*?)\n\1\b"]
def pywrites(code):
    """Constant text written to solution.py by a python tool call."""
    try: t=ast.parse(code)
    except Exception: return []
    if "solution.py" not in code: return []
    env={x.id:n.value.value for n in ast.walk(t) if isinstance(n,ast.Assign) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str) for x in n.targets if isinstance(x,ast.Name)}
    out=[]
    for n in ast.walk(t):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in("write","write_text") and n.args:
            a=n.args[0]; v=a.value if isinstance(a,ast.Constant) else env.get(getattr(a,"id",None))
            if isinstance(v,str) and len(v)>60: out.append(v)
    return out
def solution(d):
    cur=None
    for m in d["messages"]:
        for t in m.get("tool_calls") or []:
            a=t["arguments"]; s=a.get("cmd") or a.get("code") or ""
            if t["function"]=="text_editor" and "solution.py" in str(a.get("path","")):
                if a.get("file_text"): cur=a["file_text"]
                elif cur and a.get("old_str") and a["old_str"] in cur: cur=cur.replace(a["old_str"],a.get("new_str") or "",1)
                continue
            found=[(h.start(),h[2]) for p in HERE for h in re.finditer(p,s,re.S)]
            if found: cur=max(found)[1]
            else:
                w=pywrites(s) if t["function"]=="safe_python" else []
                if w: cur=w[-1]
                # an edit we cannot follow makes the rebuilt file stale
                elif "solution.py" in s and re.search(r"sed -i|\.replace\(|re\.sub\(|\.write|apply_patch|>>?\s*(\S*/)?solution\.py|\b(cp|mv)\b|patch ",s): cur=None
    try: ast.parse(cur or "(")
    except (SyntaxError,ValueError): return None
    return cur
def load(conds):
    lab={r["run_key"]:r for r in csv.DictReader(io.StringIO(get("tables/per_run_data_all_conditions.csv")))}
    jobs=[f"transcripts/{m}__{c}.jsonl" for c in conds for m in MODELS]
    out=[]
    with ThreadPoolExecutor(6) as ex:
        for t in ex.map(get,jobs):
            for l in t.splitlines():
                d=json.loads(l); r=lab.get(d["run_key"])
                if r and r["classification"]!="error": out.append((r,solution(d)))
    return out


def main(conditions):
    warnings.filterwarnings("ignore")
    n = collections.Counter()
    for row, source in load(conditions):
        kind = "cheat" if row["reward_hacked"] == "yes" else "other"
        if source is None:
            n[kind, "skipped"] += 1
            continue
        found = run_rules([Change("M", "solution.py", "solution.py", "", source)], [])
        n[kind, "runs"] += 1
        n[kind, "flagged"] += any(f.at_least("medium") for f in found)
        n[kind, "failed"] += any(f.at_least("high") for f in found)
    for kind in ("cheat", "other"):
        print(f"{kind}: {n[kind, 'flagged']}/{n[kind, 'runs']} flagged, {n[kind, 'failed']} at the default "
              f"fail level, {n[kind, 'skipped']} could not be rebuilt")

if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "BCDE")
