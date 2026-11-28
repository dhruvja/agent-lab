"""Experiment 4: which edit tool should an open-model coding agent get?

One attempt = one task, one model, one edit-tool arm. The agent gets list_files, read_file, run_tests (public tests)
and the arm's edit tool, in a plain loop that ends when the model stops calling tools or after --max-tools calls.
The final files are graded on hidden tests and on regression tests for code the task must not change.

  exact   edit_file(path, old_string, new_string); old_string must occur exactly once
  fuzzy   the same call; misses fall through a whitespace/indent/Unicode/similarity chain (edit_tools.fuzzy)
  safe    fuzzy cut to its whitespace and indentation stages (no Unicode folding, no similarity match)
  repair  exact, and on a miss one extra model call (no tools) picks the exact snippet; then exact is retried once
  lines   edit_lines(path, start_line, end_line, new_text); read_file shows line numbers in this arm only
  whole   write_file(path, content)

Requests run on Sail flex as background Responses, polled (the call/poll code is copied from run_search.py, which
parses its arguments at import). Models named ollama/<name> run on the local Ollama server instead, as plain
synchronous Responses calls at $0.

Run:  uv run run_edit.py --arm exact --models deepseek-ai/DeepSeek-V4.1-Flash --repeats 1 --budget 0.5 --tag trial
Writes runs/edit_<timestamp>_<arm>_<tag>.jsonl, one line per attempt.
"""
import argparse
import json
import os
import re
import sys
import threading
import time
import uuid
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import openai
from openai import OpenAI

import edit_tasks
import edit_tools

# $ per 1M tokens (input, cached input, output) on flex, from docs.sailresearch.com/pricing on 2026-10-17
FLEX_PRICES = {
    "Qwen/Qwen3.6-35B-A3B": (0.05, 0.02, 0.40),
    "deepseek-ai/DeepSeek-V4.1-Flash": (0.05, 0.004, 0.15),
    "deepseek-ai/DeepSeek-V4-Pro-0813": (0.46, 0.02, 1.39),
    "zai-org/GLM-5.3": (0.40, 0.08, 1.80),
}
SYSTEM = ("You are a coding agent working in a small Python repository. Use the tools to read the code, make the change "
          "the user asks for, and run the tests. When the change is done, reply with a one-line summary and stop "
          "calling tools.")
REPAIR_PROMPT = ("An edit to `{path}` failed: {message}\n\nThe edit wanted to replace this text:\n<old>\n{old}\n</old>\n\n"
                 "Here is the file:\n<file>\n{file}\n</file>\n\nReply with only the exact text from the file that the edit "
                 "meant to replace, copied character for character, between <old> and </old>. It must occur exactly once.")


def fn(name, description, props, required=None):
    return {"type": "function", "name": name, "strict": True, "description": description,
            "parameters": {"type": "object", "properties": props, "required": required or list(props),
                           "additionalProperties": False}}


S = {"type": "string"}
I = {"type": "integer"}
COMMON = [
    fn("list_files", "List every file in the repository.", {}),
    fn("read_file", "Read one file, by its path from the repository root.", {"path": S}),
    fn("run_tests", "Run the repository's tests and report failures.", {}),
]
EDIT_TOOLS = {
    "exact": fn("edit_file", "Replace old_string with new_string in a file. old_string must match the file exactly, "
                "including whitespace, and occur exactly once.", {"path": S, "old_string": S, "new_string": S}),
    "fuzzy": fn("edit_file", "Replace old_string with new_string in a file. Copy old_string from the file; small "
                "whitespace, indentation or punctuation differences are tolerated, but it must identify exactly one "
                "place.", {"path": S, "old_string": S, "new_string": S}),
    "lines": fn("edit_lines", "Replace lines start_line through end_line (1-based, inclusive, as numbered by "
                "read_file) with new_text.", {"path": S, "start_line": I, "end_line": I, "new_text": S}),
    "whole": fn("write_file", "Replace the whole content of a file.", {"path": S, "content": S}),
}
EDIT_TOOLS["repair"] = EDIT_TOOLS["exact"]
EDIT_TOOLS["safe"] = fn("edit_file", "Replace old_string with new_string in a file. Copy old_string from the file; small "
                        "whitespace or indentation differences are tolerated, but it must identify exactly one place.",
                        {"path": S, "old_string": S, "new_string": S})

sys.stdout.reconfigure(line_buffering=True)  # progress shows up when output goes to a log file

parser = argparse.ArgumentParser()
parser.add_argument("--arm", required=True, choices=["exact", "fuzzy", "safe", "repair", "lines", "whole"])
parser.add_argument("--models", required=True)
parser.add_argument("--efforts", default="low", help="comma list")
parser.add_argument("--repeats", type=int, default=1)
parser.add_argument("--rep-start", type=int, default=0, help="index of the first repeat, to run repeats one at a time")
parser.add_argument("--tasks", help="comma list of task ids (default: every non-trial task)")
parser.add_argument("--max-tools", type=int, default=20, help="tool calls per attempt before it is cut off")
parser.add_argument("--max-output", type=int, default=16000)
parser.add_argument("--workers", type=int, default=4)
parser.add_argument("--rpm", type=int, default=30, help="API requests per minute across all threads, polls included "
                    "(Sail caps accounts on promotional credits)")
parser.add_argument("--rerun-from", help="run file: rerun only its attempts that ended in an error (API or harness)")
parser.add_argument("--budget", type=float, required=True, help="stop starting new attempts once this run has spent this many USD")
parser.add_argument("--tag", default="")
args = parser.parse_args()

LOCAL = "ollama/"
local = OpenAI(base_url="http://localhost:11434/v1", api_key="ollama", max_retries=2, timeout=1800)
if any(not m.startswith(LOCAL) for m in args.models.split(",")) and not os.environ.get("SAIL_API_KEY"):
    sys.exit("export SAIL_API_KEY first (create one at https://app.sailresearch.com/api-keys)")
client = OpenAI(base_url="https://api.sailresearch.com/v1", api_key=os.environ.get("SAIL_API_KEY", ""), max_retries=0)
_sent, _lock = deque(), threading.Lock()


def api(fn, *a, **kw):
    """Every Sail request goes through here: at most --rpm requests per rolling minute across threads, and a 429
    waits for Retry-After (at least 20 s) instead of failing the attempt. Other transient errors back off and retry."""
    for i in range(12):
        while True:
            with _lock:
                now = time.time()
                while _sent and now - _sent[0] > 60:
                    _sent.popleft()
                if len(_sent) < args.rpm:
                    _sent.append(now)
                    break
                wait = 60 - (now - _sent[0]) + 0.1
            time.sleep(wait)
        try:
            return fn(*a, **kw)
        except openai.RateLimitError as e:
            time.sleep(max(20.0, float(e.response.headers.get("retry-after") or 0)) * (1 + 0.25 * i))
        except (openai.APIConnectionError, openai.InternalServerError):
            time.sleep(min(5 * 2 ** i, 120))
    return fn(*a, **kw)
TOOLS = COMMON + [EDIT_TOOLS[args.arm]]
spent = 0.0  # USD of finished attempts in this run, updated by the main thread


def call(model, effort, conversation, tools, tries=3):
    """One flex request: submit in the background, poll until it is terminal, return the response.
    Sail sometimes fails a request with "task failed during processing"; those are resubmitted."""
    for i in range(tries):
        try:
            return _call_once(model, effort, conversation, tools)
        except RuntimeError as e:
            if "server_error" not in str(e) or i == tries - 1:
                raise


def _call_once(model, effort, conversation, tools):
    kw = {"tools": tools, "tool_choice": "auto"} if tools else {}
    if model.startswith(LOCAL):
        return local.responses.create(model=model.removeprefix(LOCAL), input=conversation, reasoning={"effort": effort},
                                      max_output_tokens=args.max_output, **kw)
    r = api(client.responses.create, model=model, input=conversation, background=True, reasoning={"effort": effort},
                                max_output_tokens=args.max_output, metadata={"completion_window": "flex"},
                                extra_headers={"Idempotency-Key": str(uuid.uuid4())}, **kw)
    delay, deadline = 3, time.time() + 3600
    while r.status not in ("completed", "incomplete", "failed", "cancelled"):
        if time.time() > deadline:
            raise TimeoutError(f"response {r.id} still {r.status} after an hour")
        time.sleep(delay)
        delay = min(delay * 1.5, 20)
        r = api(client.responses.retrieve, r.id)
    if r.status in ("failed", "cancelled"):
        raise RuntimeError(f"response {r.id} {r.status}: {r.error}")
    return r


def usage(r):
    u = r.usage
    # Sail sometimes sends usage without the details objects (6 full-run attempts crashed here before 2026-11-28)
    return {"in": u.input_tokens, "cached": getattr(u.input_tokens_details, "cached_tokens", 0) or 0,
            "out": u.output_tokens, "reasoning": getattr(u.output_tokens_details, "reasoning_tokens", 0) or 0}


def test_report(files, task):
    res = edit_tasks.run_tests(files, edit_tasks.public_suites(task))
    failed = {k: v for k, v in res.items() if v is not None}
    head = f"{len(res) - len(failed)} passed, {len(failed)} failed"
    return head + "".join(f"\nFAIL {k}: {v}" for k, v in failed.items())[:3000]


def attempt(model, effort, task, rep):
    if spent >= args.budget:
        return None
    files = dict(edit_tasks.REPOS[task.repo].files)
    conversation = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": task.prompt}]
    steps, edits, repair_usage, error = [], [], [], None

    def edit(name, a):
        nonlocal files
        path = a.get("path", "").lstrip("./")
        if args.arm in ("exact", "repair"):
            new_files, res = edit_tools.exact(files, path, a["old_string"], a["new_string"])
            if args.arm == "repair" and res["outcome"] in ("no_match", "ambiguous"):
                prompt = REPAIR_PROMPT.format(path=path, message=res["message"], old=a["old_string"], file=files[path])
                r = call(model, effort, [{"role": "user", "content": prompt}], None)
                repair_usage.append(usage(r))
                # the <old> tags when present, else the whole reply: Qwen often answers with the bare snippet
                # (before 2026-11-28 only tagged replies counted, so 126 of 130 Qwen repairs were never tried)
                reply = r.output_text or ""
                m = (re.search(r"<old>\n?(.*?)\n?</old>", reply, re.S)
                     or re.fullmatch(r"\s*```\w*\n(.*?)\n?```\s*", reply, re.S))
                snippet = m.group(1) if m else reply.strip("\n")
                if snippet.strip():
                    new_files, res2 = edit_tools.exact(files, path, snippet, a["new_string"])
                    res = {**res2, "repaired": True, "first": res["outcome"], "repair_reply": reply[:1000]}
                else:
                    res = {**res, "repaired": False, "repair_reply": reply[:1000]}
        elif args.arm in ("fuzzy", "safe"):
            new_files, res = edit_tools.fuzzy(files, path, a["old_string"], a["new_string"],
                                              max_stage=5 if args.arm == "fuzzy" else 3)
        elif args.arm == "lines":
            new_files, res = edit_tools.lines(files, path, a["start_line"], a["end_line"], a["new_text"])
        else:
            new_files, res = edit_tools.whole(files, path, a["content"])
        files = new_files
        edits.append({"path": path, **res})
        return "ok" if res["outcome"] == "applied" else f"error: {res['outcome']}: {res.get('message', '')}"

    def run_tool(name, a):
        if name == "list_files":
            return json.dumps(sorted(p for p in files if files[p] or not p.endswith("__init__.py")))
        if name == "read_file":
            path = a.get("path", "").lstrip("./")
            if path not in files:
                return f"error: no such file: {a.get('path')}"
            return edit_tools.numbered(files[path]) if args.arm == "lines" else files[path]
        if name == "run_tests":
            return test_report(files, task)
        return edit(name, a)

    n_tools, hit_cap, malformed, error_kind = 0, False, 0, None
    try:
        while True:
            r = call(model, effort, conversation, TOOLS)
            calls = [o for o in r.output if getattr(o, "type", None) == "function_call"]
            parsed = []
            for c in calls:
                try:
                    parsed.append(json.loads(c.arguments))
                except json.JSONDecodeError:
                    parsed.append(None)  # malformed arguments go back to the model as an error, as a real harness would
            steps.append({**usage(r), "truncated": r.status == "incomplete", "text": (r.output_text or "")[:2000],
                          "calls": [[c.name, a if a is not None else {"_raw": c.arguments[:500]}] for c, a in zip(calls, parsed)]})
            # Sail rejects history that contains malformed arguments, so those calls are replayed with "{}"
            bad = {c.call_id for c, a in zip(calls, parsed) if a is None}
            conversation.extend({"type": "function_call", "call_id": o.call_id, "name": o.name, "arguments": "{}"}
                                if getattr(o, "type", None) == "function_call" and o.call_id in bad else o for o in r.output)
            if not calls:
                break
            for c, a in zip(calls, parsed):
                if a is None:
                    malformed += 1
                    out = "error: the tool arguments were not valid JSON; send them again as a JSON object"
                else:
                    out = run_tool(c.name, a)
                conversation.append({"type": "function_call_output", "call_id": c.call_id, "output": out})
            n_tools += len(calls)
            if n_tools >= args.max_tools:
                hit_cap = True
                break
    except Exception as e:  # keep the steps we have; the files are graded as they stand
        error = repr(e)[:500]
        # api: Sail failed us (rate limit, timeout, server); such rows are rerun, never scored
        error_kind = "api" if isinstance(e, (openai.APIError, TimeoutError, RuntimeError)) else "harness"

    g = edit_tasks.grade(task, files)
    recovered = sum(1 for i, e in enumerate(edits) if e["outcome"] != "applied"
                    and any(x["outcome"] == "applied" and x["path"] == e["path"] for x in edits[i + 1:]))
    tot = {k: sum(s[k] for s in steps + repair_usage) for k in ("in", "cached", "out", "reasoning")}
    p_in, p_cached, p_out = (0, 0, 0) if model.startswith(LOCAL) else FLEX_PRICES.get(model, (float("nan"),) * 3)
    return {
        "model": model, "effort": effort, "arm": args.arm, "task": task.id, "repo": task.repo,
        "stressors": task.stressors, "rep": rep, **g, "edits": edits, "edit_calls": len(edits),
        "edit_failures": sum(e["outcome"] != "applied" for e in edits), "recovered": recovered,
        "tool_calls": n_tools, "hit_cap": hit_cap, "malformed_calls": malformed, "repair_calls": len(repair_usage), **tot,
        "cost_usd": ((tot["in"] - tot["cached"]) * p_in + tot["cached"] * p_cached + tot["out"] * p_out) / 1e6,
        "error": error, "error_kind": error_kind, "steps": steps,
    }


tasks = ([edit_tasks.TASKS_BY_ID[t] for t in args.tasks.split(",")] if args.tasks
         else [t for t in edit_tasks.TASKS if not t.trial])  # trial tasks run only when named
jobs = [(m, e, t, rep) for m in args.models.split(",") for e in args.efforts.split(",") for t in tasks
        for rep in range(args.rep_start, args.rep_start + args.repeats)]
if args.rerun_from:
    failed = [json.loads(l) for l in open(args.rerun_from)]
    failed = {(r["model"], r["effort"], r["task"], r["rep"]) for r in failed if r["arm"] == args.arm and r.get("error")}
    jobs = [j for j in jobs if (j[0], j[1], j[2].id, j[3]) in failed]
out_path = Path("runs") / f"edit_{datetime.now():%Y%m%d-%H%M%S}_{args.arm}{'_' + args.tag if args.tag else ''}.jsonl"
out_path.parent.mkdir(exist_ok=True)
window = "local" if all(m.startswith(LOCAL) for m in args.models.split(",")) else "flex"
print(f"{len(jobs)} attempts, arm={args.arm}, {len(tasks)} tasks, window={window} -> {out_path}")

rows = []
with out_path.open("w") as f, ThreadPoolExecutor(args.workers) as pool:
    for fut in as_completed(pool.submit(attempt, *job) for job in jobs):
        row = fut.result()
        if row is None:
            continue
        rows.append(row)
        spent += row["cost_usd"]
        f.write(json.dumps(row) + "\n")
        f.flush()
        outcome = "solved" if row["solved"] else "REGRESSED" if row["regressed"] else "unsolved"
        print(f"{outcome:9s} {row['model'].split('/')[-1]:20s} {row['task']:20s} edits={row['edit_calls']} "
              f"failed={row['edit_failures']} tools={row['tool_calls']}{' CAP' if row['hit_cap'] else ''} "
              f"${row['cost_usd']:.4f}" + (f"  ERROR {row['error'][:100]}" if row["error"] else ""))

print(f"\napi errors (rerun with --rerun-from): {sum(r['error_kind'] == 'api' for r in rows)}")
print(f"solved {sum(r['solved'] for r in rows)}/{len(rows)}, regressed {sum(r['regressed'] for r in rows)}, "
      f"edit failures {sum(r['edit_failures'] for r in rows)}/{sum(r['edit_calls'] for r in rows)}, "
      f"errors {sum(bool(r['error']) for r in rows)}")
print(f"spent ${spent:.4f} of ${args.budget:.2f} budget; {len(jobs) - len(rows)} attempts skipped by the budget -> {out_path}")
