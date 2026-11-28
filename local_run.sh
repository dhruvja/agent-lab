#!/bin/bash
# Exp 4 on a local Ollama model: exact vs fuzzy vs safe (fuzzy without Unicode folding or similarity), $0.
# Usage: ./local_run.sh <rep-start> <repeats>   e.g. ./local_run.sh 0 1 for the first repeat
set -u
cd "$(dirname "$0")"
MODEL=ollama/inkling-2-mini
for arm in exact safe fuzzy; do
  uv run run_edit.py --arm "$arm" --models "$MODEL" --repeats "$2" --rep-start "$1" --budget 1 --workers 1 --tag local
done
