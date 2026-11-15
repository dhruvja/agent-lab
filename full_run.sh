#!/bin/bash
# Exp 4 full run inside the Sail promo balance: Qwen x 5 arms x 3 repeats, DeepSeek x 1 repeat, GLM left out.
# Runs one repeat at a time, so a budget stop leaves whole repeats. Stops starting runs once the
# full-run files have spent TOTAL_CAP dollars.
set -u
cd "$(dirname "$0")"
TOTAL_CAP=3.90
QWEN=Qwen/Qwen3.6-35B-A3B
DS=deepseek-ai/DeepSeek-V4.1-Flash

spent() {
  python3 -c "
import glob, json
print(sum(json.loads(l)['cost_usd'] for f in glob.glob('runs/edit_*_full.jsonl') for l in open(f) if l.strip()))"
}

for rep in 0 1 2; do
  models=$QWEN
  if [ "$rep" = 0 ]; then models=$QWEN,$DS; fi
  for arm in exact fuzzy repair lines whole; do
    left=$(python3 -c "print(round($TOTAL_CAP - $(spent), 4))")
    if python3 -c "import sys; sys.exit(0 if $left > 0.05 else 1)"; then
      echo "rep $rep $arm: \$$left left"
      uv run run_edit.py --arm "$arm" --models "$models" --repeats 1 --rep-start "$rep" --budget "$left" \
        --rpm 30 --workers 4 --tag full
    else
      echo "stopping: total cap reached"
      exit 0
    fi
  done
done
echo "done, spent \$$(spent)"
