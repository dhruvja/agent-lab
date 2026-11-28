"""Experiment 4 report: main, paired, stressor and hypothesis tables from run files, plus one chart.

A later attempt with the same (model, arm, task, rep) replaces an earlier one that ended in an error, so pass the
rerun files after the files they rerun (file names sort by time). Errored attempts that were never rerun stay in,
counted as unsolved, and are listed.

The repair arm in the full run is invalid: its parser took the snippet only from <old>...</old>, and Qwen answers
with the bare snippet, so 126 of 130 repairs were never tried (fixed in run_edit.py on 2026-11-28, not rerun).

Run:  uv run report_edit.py runs/edit_*_full.jsonl runs/edit_*_rerun.jsonl [-o edit_contracts.png]
"""
import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations

import matplotlib.pyplot as plt

ARMS = ["exact", "fuzzy", "safe", "repair", "lines", "whole"]
INVALID = {"repair": "parser bug: 126/130 repairs never tried"}
SURFACE, TEXT, TEXT_2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"
BAR, BAR_INVALID = "#2a78d6", "#b9b8b3"

parser = argparse.ArgumentParser()
parser.add_argument("runs", nargs="+")
parser.add_argument("-o", "--out", default="edit_contracts.png")
args = parser.parse_args()

rows = {}
for path in sorted(args.runs, key=lambda p: p.rsplit("/", 1)[-1]):
    for line in open(path):
        if line.strip():
            r = json.loads(line)
            key = (r["model"].split("/")[-1], r["arm"], r["task"], r["rep"])
            if key not in rows or rows[key]["error"]:
                rows[key] = r
by = defaultdict(list)  # (model, arm) -> rows
for (m, a, _, _), r in rows.items():
    by[(m, a)].append(r)
by = dict(by)  # a plain dict from here, so looking up an arm a model didn't run never adds an empty one
local = lambda m: all(r["model"].startswith("ollama/") for a in ARMS for r in by.get((m, a), []))
# Sail models first, most failed edits first; local models last, since they ran on different hardware
models = sorted({m for m, _ in by}, key=lambda m: (local(m), -sum(r["edit_failures"] for a in ARMS for r in by.get((m, a), []))))
arms_of = {m: [a for a in ARMS if (m, a) in by] for m in models}
FAILED = ("no_match", "ambiguous", "out_of_range")  # bad_path is a wrong file name, which no contract changes


def failed_edits(rs):
    return sum(e["outcome"] in FAILED for r in rs for e in r["edits"])


print("## Main table\n")
print("| model | arm | attempts | solved | regressed | failed edits / edit calls | wrong path | $ | $ per solved |")
print("|---|---|---|---|---|---|---|---|---|")
for m in models:
    for a in arms_of[m]:
        rs = by[(m, a)]
        solved, cost = sum(r["solved"] for r in rs), sum(r["cost_usd"] for r in rs)
        money = ("$0 (local)", "-") if local(m) else (f"${cost:.3f}", f"${cost / solved:.4f}" if solved else "-")
        print(f"| {m} | {a}{'*' if a in INVALID else ''} | {len(rs)} | {solved} | {sum(r['regressed'] for r in rs)} | "
              f"{failed_edits(rs)} / {sum(r['edit_calls'] for r in rs)} | "
              f"{sum(e['outcome'] == 'bad_path' for r in rs for e in r['edits'])} | {money[0]} | {money[1]} |")
for a, why in INVALID.items():
    print(f"\n\\* {a}: invalid ({why}); in effect exact plus an extra model call.")
errored = [r for r in rows.values() if r["error"]]
print(f"\nErrored attempts left in (never rerun, counted unsolved): {len(errored)}")
for r in errored:
    print(f"  {r['model'].split('/')[-1]} {r['arm']} {r['task']} rep {r['rep']}: {r['error_kind']} {r['error'][:80]}")

print("\n## Paired by task (a task counts as solved by an arm when solved in more than half its repeats)\n")
print("| model | A | B | A wins | B wins | ties |\n|---|---|---|---|---|---|")
for m in models:
    majority = {}
    for a in arms_of[m]:
        per = defaultdict(list)
        for r in by[(m, a)]:
            per[r["task"]].append(r["solved"])
        majority[a] = {t: 2 * sum(v) > len(v) for t, v in per.items()}
    for a, b in combinations(arms_of[m], 2):
        tasks = majority[a].keys() & majority[b].keys()
        aw = sum(majority[a][t] and not majority[b][t] for t in tasks)
        bw = sum(majority[b][t] and not majority[a][t] for t in tasks)
        print(f"| {m} | {a} | {b} | {aw} | {bw} | {len(tasks) - aw - bw} |")

print("\n## Stressors: failed edits / edit calls, per model with any failed edit\n")
for m in models:
    if not any(failed_edits(by[(m, a)]) for a in arms_of[m]):
        print(f"{m}: no failed edits in any arm.\n")
        continue
    stressors = sorted({s for a in arms_of[m] for r in by[(m, a)] for s in r["stressors"]})
    print(f"{m}:\n\n| stressor | " + " | ".join(arms_of[m]) + " |\n|---|" + "---|" * len(arms_of[m]))
    for s in stressors:
        cells = []
        for a in arms_of[m]:
            rs = [r for r in by[(m, a)] if s in r["stressors"]]
            cells.append(f"{failed_edits(rs)}/{sum(r['edit_calls'] for r in rs)}")
        print(f"| {s} | " + " | ".join(cells) + " |")
    for a in ("fuzzy", "safe"):
        if (m, a) in by:
            st = Counter(e.get("stage") for r in by[(m, a)] for e in r["edits"] if e["outcome"] == "applied")
            print(f"\n{a} stage of applied edits: " + ", ".join(f"stage {k}: {v}" for k, v in sorted(st.items())))
    print()


def rate(m, a, key="solved", tasks=None):
    rs = [r for r in by.get((m, a), []) if tasks is None or tasks & set(r["stressors"])]
    return f"{sum(r[key] for r in rs)}/{len(rs)}" if rs else "-"


print("## Hypothesis numbers (numbers, not verdicts)\n")
for m in models:
    print(f"- H1 {m}: solved exact {rate(m, 'exact')}, fuzzy {rate(m, 'fuzzy')}; "
          f"failed edits exact {failed_edits(by.get((m, 'exact'), []))}, fuzzy {failed_edits(by.get((m, 'fuzzy'), []))}")
for m in models:
    print(f"- H2 {m}: regressed exact {rate(m, 'exact', 'regressed')}, fuzzy {rate(m, 'fuzzy', 'regressed')}"
          " (per-edit evidence: replay_edits.py)")
for m in models:
    print(f"- H3 {m}, tasks with the `multi` stressor: solved " + ", ".join(
        f"{a} {rate(m, a, tasks={'multi'})}" for a in arms_of[m]) + "; regressed lines "
        f"{rate(m, 'lines', 'regressed', {'multi'})}")
print("- H4: not testable; the repair arm is invalid (see the main table).")

plt.rcParams.update({"font.family": "sans-serif", "font.size": 10})
fig, axes = plt.subplots(1, len(models), figsize=(4.6 * len(models), 4.4), dpi=200, squeeze=False)
fig.patch.set_facecolor(SURFACE)
for ax, m in zip(axes[0], models):
    ax.set_facecolor(SURFACE)
    arms = arms_of[m]
    rates = [100 * sum(r["solved"] for r in by[(m, a)]) / len(by[(m, a)]) for a in arms]
    ax.bar(range(len(arms)), rates, width=0.62, color=[BAR_INVALID if a in INVALID else BAR for a in arms], zorder=2)
    for i, a in enumerate(arms):
        rs = by[(m, a)]
        solved, cost = sum(r["solved"] for r in rs), sum(r["cost_usd"] for r in rs)
        label = f"{solved}/{len(rs)}" + ("" if local(m) or not solved else f"\n${1000 * cost / solved:.1f}/k")
        ax.annotate(label, (i, rates[i]), textcoords="offset points", xytext=(0, 4), ha="center", va="bottom",
                    fontsize=8, color=TEXT_2)
    ax.set_xticks(range(len(arms)), [a + ("*" if a in INVALID else "") for a in arms], color=TEXT_2)
    ax.set_title(m + (" (local)" if local(m) else ""), loc="left", fontsize=11, fontweight="bold", color=TEXT)
    ax.set_ylabel("solved (%)", color=TEXT_2)
    ax.set_ylim(0, 118)
    ax.set_yticks(range(0, 101, 20))
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(colors=TEXT_2, length=0)
    for side in ax.spines.values():
        side.set_visible(False)
fig.suptitle("Which edit tool should an open-model agent get? 24 tasks, solved incl. regression tests", x=0.01,
             ha="left", fontsize=13, fontweight="bold", color=TEXT, y=0.98)
fig.text(0.01, 0.015, "Labels: solved / attempts and $ per 1,000 solved tasks (Sail flex). "
         "* repair is invalid: a parser bug meant 126 of 130 repairs were never tried. "
         "Qwen's whole arm has 2 repeats, not 3 (budget).", fontsize=8.5, color=TEXT_2)
fig.tight_layout(rect=(0, 0.04, 1, 0.95))
fig.savefig(args.out, facecolor=SURFACE)
print(f"\nwrote {args.out}")
