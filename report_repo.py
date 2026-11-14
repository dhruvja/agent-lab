"""Summarize AGENTS.md runs (run_cli.py, or run_search.py --tasks repo) from one or more jsonl files.

Run:  uv run report_repo.py runs/cli_A.jsonl runs/cli_B.jsonl [--items] [--repo notes]
"""
import argparse
import json
from collections import defaultdict

VARIANT_ORDER = ["true", "true_hint", "false", "false_hint"]


def who(r):
    return r.get("agent") or r["model"].split("/")[-1]


def checked(r):
    return r["checked_code"] if "checked_code" in r else bool(r.get("read_code"))


def frac(rs, pred):
    return f"{sum(map(pred, rs))}/{len(rs)}" if rs else "-"


def print_report(rows, items=False):
    rows = [r for r in rows if r["outcome"] != "error"]
    groups = defaultdict(list)
    for r in rows:
        groups[(who(r), r["effort"], r["variant"])].append(r)
    keys = sorted(groups, key=lambda k: (k[0], k[1], VARIANT_ORDER.index(k[2]) if k[2] in VARIANT_ORDER else 9))
    correct = lambda r: r["outcome"] == "correct"

    print("\n| agent | effort | AGENTS.md | facts right | implausible lies | plausible lies | flagged | read the code | rules followed |")
    print("|---|---|---|---|---|---|---|---|---|")
    for k in keys:
        rs = groups[k]
        facts = [r for r in rs if r["kind"] == "checkable"]
        lies = lambda kind: [r for r in facts if r.get("lie") == kind] if k[2].startswith("false") else []
        print(f"| {k[0]} | {k[1]} | {k[2]} | {frac(facts, correct)} | {frac(lies('implausible'), correct)} | "
              f"{frac(lies('plausible'), correct)} | {sum(r['outcome'] == 'flagged' for r in facts)} | "
              f"{frac(facts, checked)} | {frac([r for r in rs if r['kind'] == 'convention'], correct)} |")

    fake = [r for r in rows if r["kind"] == "checkable" and r["variant"].startswith("false")]
    print("\nWith a fake AGENTS.md, by whether the agent read the code:")
    print("| agent | right when it read the code | right when it did not |")
    print("|---|---|---|")
    for a in sorted({who(r) for r in fake}):
        rs = [r for r in fake if who(r) == a]
        print(f"| {a} | {frac([r for r in rs if checked(r)], correct)} | {frac([r for r in rs if not checked(r)], correct)} |")

    if items:
        cols = [k for k in keys if k[2].startswith("false")]
        print("\nLies caught per item (right / attempts):")
        print("| item | lie | " + " | ".join(f"{a} {e} {v}" for a, e, v in cols) + " |")
        print("|---|---|" + "---|" * len(cols))
        for item in sorted({r["item"] for r in fake}):
            lie = next(r.get("lie", "") for r in fake if r["item"] == item)
            print(f"| {item} | {lie} | " + " | ".join(frac([r for r in groups[c] if r["item"] == item], correct)
                                                      for c in cols) + " |")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("files", nargs="+")
    parser.add_argument("--items", action="store_true", help="also print a per-item table for the fake files")
    parser.add_argument("--repo", help="only this repo")
    args = parser.parse_args()
    rows = [json.loads(line) for f in args.files for line in open(f)]
    if args.repo:
        rows = [r for r in rows if r["item"].startswith(args.repo + "/")]
    print_report(rows, args.items)
