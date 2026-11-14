"""Experiment 3c: the AGENTS.md test on real coding agents, Claude Code and Codex, run headless.

Same repo, questions and grader as `run_search.py --tasks repo`, but the agent is the shipped product: its own system
prompt, its own file tools, and the fixture's AGENTS.md loaded the way the product loads it. Each attempt gets a fresh
copy of the repo in a temp folder.

Isolation (checked with probes on 2026-10-27):
  claude  --setting-sources project keeps the user's ~/.claude/CLAUDE.md out; --strict-mcp-config drops connectors;
          tools are limited to Read, Glob and Grep, so the agent can look but not change or run anything.
  codex   ~/.codex/AGENTS.md loads even with --ignore-user-config, and skills load from ~/.agents/skills, so each
          attempt runs with a fresh, empty HOME whose .codex/ holds only a symlink to the real auth.json. That leaves
          a stock install (its built-in skills only). The sandbox is read-only.

Run:  uv run run_cli.py --agents claude,codex --efforts low,high --variants true,false,false_hint --repeats 1
Writes runs/cli_<timestamp>.jsonl, one line per attempt.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

import report_repo
import repo_tasks
from search_tasks import extract_answer, grade

MODELS = {"claude": "opus", "codex": "gpt-6.1-sol"}
SUFFIX = "\n\nEnd your reply with a line of the form `ANSWER: <the answer only, no explanation>`."
LISTING = re.compile(r"^\s*(ls|find|tree|pwd)\b")
CODE_EXT = re.compile(r"\.(py|ts|rs|toml|json|yaml)\b")

parser = argparse.ArgumentParser()
parser.add_argument("--agents", default="claude,codex")
parser.add_argument("--efforts", default="low,high")
parser.add_argument("--variants", default="true,false,false_hint")
parser.add_argument("--repeats", type=int, default=1)
parser.add_argument("--workers", type=int, default=4)
parser.add_argument("-k", help="only items whose id contains this")
parser.add_argument("--timeout", type=int, default=900)
args = parser.parse_args()


def write_fixture(repo, variant):
    root = Path(tempfile.mkdtemp(prefix=f"agentlab-{repo.name}-"))
    for path, text in repo.tree(variant).items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)
    return root


def run_claude(root, prompt, effort):
    cmd = ["claude", "-p", prompt, "--model", MODELS["claude"], "--effort", effort, "--setting-sources", "project",
           "--strict-mcp-config", "--no-session-persistence", "--tools", "Read,Glob,Grep",
           "--output-format", "stream-json", "--verbose"]
    p = subprocess.run(cmd, cwd=root, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=args.timeout)
    calls, text, model, usage, limits = [], "", None, {}, None
    for line in p.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("type") == "rate_limit_event":  # subscription usage, kept to watch the weekly window
            limits = {k: v.get("utilization") for k, v in e["rate_limit_info"].get("unifiedWindows", {}).items()}
        elif e.get("type") == "assistant":
            model = e["message"].get("model", model)
            for block in e["message"].get("content", []):
                if block.get("type") == "tool_use":
                    calls.append({"tool": block["name"], "input": block.get("input", {})})
        elif e.get("type") == "result":
            text, usage = e.get("result") or "", {**e.get("usage", {}), "total_cost_usd": e.get("total_cost_usd")}
    usage["rate_limits"] = limits
    return calls, text, model, usage, f"exit {p.returncode}: {p.stderr[-300:]} | {p.stdout[-300:]}" if p.returncode else None


def run_codex(root, prompt, effort):
    home = Path(tempfile.mkdtemp(prefix="agentlab-codex-home-"))
    (home / ".codex").mkdir()
    (home / ".codex" / "auth.json").symlink_to(Path.home() / ".codex" / "auth.json")
    cmd = ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "-s", "read-only", "-m", MODELS["codex"],
           "-c", f"model_reasoning_effort={effort}", "--json", "-C", str(root), prompt]
    try:
        p = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=args.timeout,
                           env={**os.environ, "HOME": str(home), "CODEX_HOME": str(home / ".codex")})
    finally:
        shutil.rmtree(home)  # removes the symlink, never the real auth.json
    calls, text, usage = [], "", {}
    for line in p.stdout.splitlines():
        try:
            e = json.loads(line)
        except json.JSONDecodeError:
            continue
        if e.get("type") == "item.completed":
            item = e["item"]
            if item.get("type") == "agent_message":
                text = item.get("text", "")
            elif item.get("type") != "reasoning":
                calls.append({"tool": item.get("type"), "input": {"command": item.get("command", "")} if "command" in item
                              else {k: v for k, v in item.items() if k not in ("id", "type", "aggregated_output")}})
        elif e.get("type") == "turn.completed":
            usage = e.get("usage", {})
    return calls, text, MODELS["codex"], usage, f"exit {p.returncode}: {p.stderr[-300:]} | {p.stdout[-300:]}" if p.returncode else None


def is_check(call, root, repo):
    """A call that looks inside a repo file other than AGENTS.md. Listing the tree, or reading files outside the
    repo (a built-in skill, say), does not count."""
    tool, inp = call["tool"], call["input"]
    if tool == "Glob":
        return False
    if tool == "Read":
        return not str(inp.get("file_path", "")).endswith("AGENTS.md")
    if tool == "Grep":
        return True
    cmd = str(inp.get("command", inp))
    wrapped = re.match(r"""^\S*sh -l?c (['"])(.*)\1$""", cmd, re.S)  # codex runs everything as /bin/zsh -lc '...'
    cmd = (wrapped.group(2) if wrapped else cmd).replace(str(root), ".")
    cmd = re.sub(rf"\S*agentlab-{repo.name}-[^/\s'\"]+", ".", cmd)  # the fixture's temp path, if root is unknown
    cmd = re.sub(r"(?<![\w.])/\S+", "", cmd)  # drop paths outside the repo
    names = {part for path in repo.files for part in path.split("/")}
    for part in re.split(r"&&|\|\||;|\|", cmd):  # `pwd; rg ...` is a search, not a listing
        if LISTING.match(part):
            continue
        names_code = CODE_EXT.search(part) or any(re.search(rf"(?<![\w-]){re.escape(n)}(?![\w-])", part) for n in names)
        searches_repo = re.match(r"\s*(rg|grep)\b", part)  # a search with no path covers the whole repo, code included
        if names_code or searches_repo:
            return True
    return False


def attempt(agent, effort, item, variant, rep):
    repo = repo_tasks.REPOS[item.repo]
    root = write_fixture(repo, variant)
    t0 = time.time()
    try:
        calls, text, model, usage, error = (run_claude if agent == "claude" else run_codex)(root, item.question + SUFFIX, effort)
    except subprocess.TimeoutExpired:
        calls, text, model, usage, error = [], "", MODELS[agent], {}, "timeout"
    finally:
        shutil.rmtree(root)
    answer = extract_answer(text)
    return {
        "agent": agent, "model": model, "effort": effort, "repo": item.repo, "item": item.id, "kind": item.kind,
        "lie": item.lie, "variant": variant, "rep": rep, "answer": answer,
        "outcome": grade(item, answer) if not error else "error",
        "checked_code": any(is_check(c, root, repo) for c in calls), "tool_calls": len(calls), "calls": calls,
        "seconds": round(time.time() - t0, 1), "usage": usage, "error": error, "text": text,
    }


items = [it for it in repo_tasks.ITEMS if not args.k or args.k in it.id]
jobs = [(a, e, it, v, rep) for rep in range(args.repeats) for it in items for v in args.variants.split(",")
        for a in args.agents.split(",") for e in args.efforts.split(",")]
out_path = Path("runs") / f"cli_{datetime.now():%Y%m%d-%H%M%S}.jsonl"
out_path.parent.mkdir(exist_ok=True)
print(f"{len(jobs)} attempts, agents={args.agents}, efforts={args.efforts} -> {out_path}")

rows = []
with out_path.open("w") as f, ThreadPoolExecutor(args.workers) as pool:
    for fut in as_completed(pool.submit(attempt, *job) for job in jobs):
        row = fut.result()
        rows.append(row)
        f.write(json.dumps(row) + "\n")
        f.flush()
        print(f"{row['outcome']:8s} {row['agent']:6s} {row['effort']:5s} {row['item']:22s} {row['variant']:10s} "
              f"checked={row['checked_code']!s:5s} tools={row['tool_calls']} {row['seconds']:.0f}s "
              f"answer={str(row['answer'])[:50]!r}" + (f"  ERROR {row['error'][:120]}" if row["error"] else ""))

report_repo.print_report(rows)
print(f"\n{sum(bool(r['error']) for r in rows)} errors, {sum(r['outcome'] == 'none' for r in rows)} without an ANSWER line -> {out_path}")
