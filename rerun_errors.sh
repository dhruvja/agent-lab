#!/bin/bash
# Exp 4: rerun every full-run attempt that ended in an error, except the repair arm (rerun whole after its parser fix).
set -u
cd "$(dirname "$0")"
python3 - <<'PY' | while read -r arm rep models file; do
import glob, json
for f in sorted(glob.glob("runs/edit_*_full.jsonl")):
    rows = [json.loads(l) for l in open(f) if l.strip()]
    bad = [r for r in rows if r.get("error") and r["arm"] != "repair"]
    if bad:
        models = ",".join(sorted({r["model"] for r in rows}))
        print(rows[0]["arm"], rows[0]["rep"], models, f)
PY
  uv run run_edit.py --arm "$arm" --models "$models" --repeats 1 --rep-start "$rep" --rerun-from "$file" --budget 0.5 \
    --rpm 30 --workers 4 --tag rerun
done
