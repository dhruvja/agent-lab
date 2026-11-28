"""Experiment 4 offline replay: judge loose edit matches without calling a model.

For each exact, fuzzy or safe attempt in the given run files, rebuild the file state from the logged tool calls and
check that the replay reproduces every logged edit outcome and the final grade. Then judge two sets of edits:

  actual          edits the arm's own tool applied at fuzzy stage 2-5 (what really happened)
  counterfactual  edits exact rejected as no_match, re-run through safe and fuzzy on the same file state

A loose match is judged by its kept lines: the lines that the model's old_string -> new_string diff leaves unchanged.
Each kept line in the result is compared with that line in the file:
  clean     identical
  trailing  differs only in trailing whitespace
  indent    differs in leading whitespace (indentation is code in Python)
  content   differs in anything else: the edit rewrote text the model meant to keep. Split by comparing the result
            with what the model intended (the result with the kept lines put back), parsed, docstrings dropped:
            prose (same code: only comments or docstrings changed), code (different code), syntax (no longer parses),
            model (the model's intended edit doesn't parse either, so the tool can't be blamed)

Runs logged before 2026-11-28 (the Qwen/DeepSeek full run) used a fuzzy tool that turned a tab-indented block into
spaces when the match started at an unindented line; replay those with --legacy-tabs so the replay matches the logs.

Run:  uv run replay_edits.py --legacy-tabs runs/edit_*_full.jsonl
      uv run replay_edits.py runs/edit_*_local.jsonl
"""
import argparse
import ast
import difflib
import json
from collections import Counter, defaultdict

import edit_tasks
import edit_tools

MAX_STAGE = {"fuzzy": 5, "safe": 3}
RANK = ["clean", "trailing", "indent", "content"]
COLS = ["clean", "trailing", "indent", "prose", "code", "syntax", "model"]

parser = argparse.ArgumentParser()
parser.add_argument("files", nargs="+")
parser.add_argument("--legacy-tabs", action="store_true", help="replay with the pre-2026-11-28 reindent bug")
parser.add_argument("--show", type=int, default=0, help="print this many code- or syntax-changing examples per set")
args = parser.parse_args()


def apply(arm, files, path, old, new):
    if arm == "exact":
        return edit_tools.exact(files, path, old, new)
    return edit_tools.fuzzy(files, path, old, new, max_stage=MAX_STAGE[arm], legacy_tabs=args.legacy_tabs)


def code_of(src):
    """The parsed module with docstrings dropped, or None if it doesn't parse."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return None
    for node in ast.walk(tree):
        if (isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body
                and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)):
            node.body = node.body[1:] or [ast.Pass()]
    return ast.dump(tree)


def judge(files, path, old, new, res, new_files):
    """Worst collateral class over the kept lines (a COLS entry), with the first offending (file, result) line pair."""
    if res.get("stage", 1) == 1:
        return "clean", None
    i = res["line"] - 1
    olines, nlines = edit_tools._lines(old), edit_tools._lines(new) if new else []
    flines = edit_tools._lines(files[path])[i:i + len(olines)]
    result = edit_tools._lines(new_files[path])
    rlines = result[i:i + len(nlines)]
    worst, example, intended = "clean", None, list(rlines)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, olines, nlines, autojunk=False).get_opcodes():
        if tag != "equal":
            continue
        for j, (f, r) in enumerate(zip(flines[i1:i2], rlines[j1:j2]), j1):
            intended[j] = f
            kind = ("clean" if f == r else "trailing" if f.rstrip() == r.rstrip()
                    else "indent" if f.strip() == r.strip() else "content")
            if RANK.index(kind) > RANK.index(worst):
                worst, example = kind, (f, r)
    if worst != "content":
        return worst, example
    got, want = code_of(new_files[path]), code_of("\n".join(result[:i] + intended + result[i + len(nlines):]))
    return ("model" if want is None else "syntax" if got is None else "prose" if got == want else "code"), example


actual = defaultdict(Counter)  # (model, arm, stage) -> class counts
counter = defaultdict(Counter)  # (model, via) -> outcome/class counts
examples = defaultdict(list)
mismatches, replayed = [], 0
for path in args.files:
    for line in open(path):
        if not line.strip():
            continue
        row = json.loads(line)
        if row["arm"] not in ("exact", "fuzzy", "safe"):
            continue  # repair's repaired old_string isn't logged; lines/whole have no loose matching
        model, arm = row["model"].split("/")[-1], row["arm"]
        task = edit_tasks.TASKS_BY_ID[row["task"]]
        files = dict(edit_tasks.REPOS[task.repo].files)
        logged = iter(row["edits"])
        done = False
        for step in row["steps"]:
            for name, a in step["calls"]:
                if name != "edit_file" or "_raw" in a:
                    continue
                log = next(logged, None)
                if log is None or not {"old_string", "new_string"} <= a.keys():
                    done = True  # the runner stopped here (harness error), so the replay does too
                    break
                p = a.get("path", "").lstrip("./")
                new_files, res = apply(arm, files, p, a["old_string"], a["new_string"])
                if (res["outcome"], res.get("stage")) != (log["outcome"], log.get("stage")):
                    mismatches.append((path, row["task"], row["rep"], log, res))
                if arm != "exact" and res["outcome"] == "applied" and res.get("stage", 1) > 1:
                    kind, ex = judge(files, p, a["old_string"], a["new_string"], res, new_files)
                    actual[(model, arm, res["stage"])][kind] += 1
                    if kind in ("code", "syntax"):
                        examples[f"actual {model} {arm}"].append((row["task"], res["stage"], ex))
                if arm == "exact" and res["outcome"] == "no_match":
                    for via in ("safe", "fuzzy"):
                        f2, r2 = apply(via, files, p, a["old_string"], a["new_string"])
                        if r2["outcome"] != "applied":
                            counter[(model, via)][r2["outcome"]] += 1
                            continue
                        kind, ex = judge(files, p, a["old_string"], a["new_string"], r2, f2)
                        counter[(model, via)][f"stage {r2['stage']} {kind}"] += 1
                        if kind in ("code", "syntax"):
                            examples[f"counterfactual {model} {via}"].append((row["task"], r2["stage"], ex))
                files = new_files
            if done:
                break
        g = edit_tasks.grade(task, files)
        if (g["solved"], g["regressed"]) != (row["solved"], row["regressed"]):
            mismatches.append((path, row["task"], row["rep"], "grade", g["solved"], row["solved"]))
        replayed += 1

print(f"replayed {replayed} attempts; {len(mismatches)} mismatches with the logs")
for m in mismatches[:10]:
    print("  MISMATCH", m)

print("\nActual loose matches (edits the arm applied at stage 2-5), by worst kept-line change:")
print("| model | arm | stage | edits | " + " | ".join(COLS) + " |\n|---|---|---|---|" + "---|" * len(COLS))
for (model, arm, stage), c in sorted(actual.items()):
    print(f"| {model} | {arm} | {stage} | {sum(c.values())} | " + " | ".join(str(c[k]) for k in COLS) + " |")

print("\nExact's no_match edits, re-run through safe and fuzzy on the same file state:")
for (model, via), c in sorted(counter.items()):
    print(f"  {model} via {via}: {sum(c.values())} edits: " + ", ".join(f"{k} {v}" for k, v in sorted(c.items())))

for name, exs in sorted(examples.items()):
    for task_id, stage, (f, r) in exs[:args.show]:
        print(f"\n[{name}] {task_id} stage {stage}, first kept line that changed:\n  file:   {f!r}\n  result: {r!r}")
