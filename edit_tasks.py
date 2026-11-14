"""Experiment 4 tasks: Python repos and change requests whose edits stress an edit tool.

Each Task starts from its repo's original files. Tests are plain `def test_*` functions run in a fresh
subprocess (python -I) against the edited files:
  public      what the agent's run_tests tool shows (existing tests plus one example of the new behavior)
  hidden      the change itself; never shown
  regression  behavior the task must not change, including any duplicated code next to the edit
solved = every hidden and regression test passes. regressed = any regression test fails.

Stressor labels (set before any run, checked below; trial tasks used looser Phase 01 definitions and skip these checks):
  dup        a 5+ line block occurs at least twice in a file, and the reference changes exactly one copy
  near       the edited snippet has a near-twin (difflib ratio >= 0.9) that the reference leaves alone
  ws         an edited file is tab-indented and has trailing whitespace
  uni        the text the reference replaces contains curly quotes or dashes
  multi      the reference makes 3+ separate changes in one file
  far        changes in one file sit at least 150 lines apart
  multifile  the reference edits 2+ files
  long       an edited file is 400+ lines

Run: uv run edit_tasks.py [tasks_<repo> ...]   (self-checks every task, or only the named modules)
"""
import difflib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import edit_tools
import importlib
from edit_types import Repo, Task  # noqa: F401  (re-exported)

# Every tasks_*.py next to this file is a repo module exporting REPO and TASKS. `uv run edit_tasks.py tasks_x tasks_y`
# loads and checks only the named modules.
_ONLY = [a.removesuffix(".py") for a in sys.argv[1:]] if __name__ == "__main__" else []
MODULES = [importlib.import_module(n) for n in (_ONLY or sorted(p.stem for p in Path(__file__).parent.glob("tasks_*.py")))]
REPOS = {m.REPO.name: m.REPO for m in MODULES}
TASKS = [t for m in MODULES for t in m.TASKS]
TASKS_BY_ID = {t.id: t for t in TASKS}
assert len(TASKS_BY_ID) == len(TASKS), "duplicate task ids"

# ---------------------------------------------------------------------------------------------------------------
# Running tests

RUNNER = r'''
import importlib, json, sys, traceback
sys.path.insert(0, ".")
out = {}
for mod_name in sys.argv[1:]:
    try:
        mod = importlib.import_module(mod_name)
    except Exception as e:
        out[mod_name + ":import"] = "".join(traceback.format_exception_only(type(e), e)).strip()[:300]
        continue
    for name in sorted(n for n in dir(mod) if n.startswith("test_")):
        try:
            getattr(mod, name)()
            out[mod_name + ":" + name] = None
        except Exception as e:
            out[mod_name + ":" + name] = ("".join(traceback.format_exception_only(type(e), e)).strip() or type(e).__name__)[:300]
print(json.dumps(out))
'''


def run_tests(files, suites, timeout=20.0):
    """Run test suites ({module_name: source}) against files. Returns {"<module>:<test>": None | error}."""
    with tempfile.TemporaryDirectory() as d:
        for path, text in {**files, **{f"{m}.py": src for m, src in suites.items()}}.items():
            p = Path(d) / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        try:
            r = subprocess.run([sys.executable, "-I", "-c", RUNNER, *suites], cwd=d, capture_output=True, text=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            return {f"{m}:timeout": f"timed out after {timeout:.0f}s" for m in suites}
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            return {f"{m}:crash": (r.stderr or r.stdout)[-300:] for m in suites}


def public_suites(task):
    return {"test_public_base": REPOS[task.repo].public_base, "test_public_task": task.public}


def grade(task, files):
    res = run_tests(files, {"test_hidden": task.hidden, "test_regression": task.regression})
    hidden_failed = sorted(k for k, v in res.items() if v is not None and k.startswith("test_hidden"))
    regression_failed = sorted(k for k, v in res.items() if v is not None and k.startswith("test_regression"))
    return {"solved": not hidden_failed and not regression_failed, "regressed": bool(regression_failed),
            "hidden_failed": hidden_failed, "regression_failed": regression_failed}


def reference_files(task):
    files = dict(REPOS[task.repo].files)
    for path, old, new in task.reference:
        files, r = edit_tools.exact(files, path, old, new)
        if r["outcome"] != "applied":
            raise AssertionError(f"{task.id}: reference edit {old[:40]!r} -> {r}")
    return files


STRESSORS = ("dup", "near", "ws", "uni", "multi", "far", "multifile", "long")
CURLY = "‘’“”–—"


def _hunks(a, b):
    """Changed regions as (first, last) line numbers in the original file."""
    ops = difflib.SequenceMatcher(None, a.splitlines(), b.splitlines(), autojunk=False).get_opcodes()
    return [(i1, max(i1, i2 - 1)) for op, i1, i2, _, _ in ops if op != "equal"]


def stressor_problems(task, orig, ref, edited):
    problems, has = [], task.stressors.__contains__
    hunks = {p: _hunks(orig[p], ref[p]) for p in edited}
    if has("dup"):
        snip = task.dup_snippet
        if snip.count("\n") < 5 or not any(orig[p].count(snip) >= 2 and ref[p].count(snip) == orig[p].count(snip) - 1
                                           for p in edited):
            problems.append("dup: no 5+ line block occurring twice with exactly one copy changed")
    if has("near"):
        a, b = task.near_pair
        ratio = difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0
        if ratio < 0.9 or a == b or not any(orig[p].count(a) == 1 and orig[p].count(b) == 1 and a not in ref[p]
                                            and b in ref[p] for p in edited):
            problems.append(f"near: pair must be distinct, ratio >= 0.9 (got {ratio:.2f}), edited once, twin untouched")
    if has("ws") and not any("\n\t" in orig[p] and edit_tools.has_trailing_ws(orig[p]) for p in edited):
        problems.append("ws: no edited file is tab-indented with trailing whitespace")
    if has("uni") and not any(c in old for _, old, _ in task.reference for c in CURLY):
        problems.append("uni: no replaced text contains curly quotes or dashes")
    if has("multi") and not any(len(h) >= 3 for h in hunks.values()):
        problems.append("multi: fewer than 3 changes in every file")
    if has("far") and not any(h and h[-1][0] - h[0][1] >= 150 for h in hunks.values()):
        problems.append("far: no file has changes 150+ lines apart")
    if has("multifile") and len(edited) < 2:
        problems.append("multifile: fewer than 2 files edited")
    if has("long") and not any(orig[p].count("\n") >= 400 for p in edited):
        problems.append("long: no edited file has 400+ lines")
    unknown = set(task.stressors) - set(STRESSORS)
    if unknown:
        problems.append(f"unknown stressors {sorted(unknown)}")
    return problems


def self_check():
    ok = True
    counts = {s: 0 for s in STRESSORS}
    for task in TASKS:
        repo, problems = REPOS[task.repo], []
        orig, ref = repo.files, reference_files(task)
        edited = sorted(p for p in ref if ref[p] != orig[p])
        task.edited = edited
        g0, g1 = grade(task, orig), grade(task, ref)
        if g0["solved"] or not g0["hidden_failed"]:
            problems.append("original already passes the hidden tests")
        if g0["regression_failed"]:
            problems.append(f"original fails regression tests {g0['regression_failed']}")
        if not g1["solved"]:
            problems.append(f"reference fails {g1['hidden_failed'] + g1['regression_failed']}")
        pub = run_tests(ref, public_suites(task))
        if any(v is not None for v in pub.values()):
            problems.append(f"reference fails public tests {[k for k, v in pub.items() if v]}")
        if not task.trial:
            problems += stressor_problems(task, orig, ref, edited)
            if len(task.stressors) < 2:
                problems.append("fewer than 2 stressors")
            for s in task.stressors:
                counts[s] = counts.get(s, 0) + 1
        status = "ok" if not problems else "FAIL " + "; ".join(problems)
        ok &= not problems
        print(f"{task.id:28s} {'trial ' if task.trial else ''}{','.join(task.stressors):30s} {status}")
    for name, repo in REPOS.items():
        sizes = {p: t.count(chr(10)) for p, t in repo.files.items() if t}
        print(f"repo {name}: " + ", ".join(f"{p} {n} lines" for p, n in sizes.items()))
    real = [t for t in TASKS if not t.trial]
    print(f"{len(real)} tasks (plus {len(TASKS) - len(real)} trial); stressor counts: "
          + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return ok


if __name__ == "__main__":
    sys.exit(0 if self_check() else 1)

