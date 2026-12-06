#!/bin/bash
# Grade Qwen3.6's BFCL and GSM8K replies next to the production 14B's from the one-card window (Berkeley's unmodified
# AST checker; GSM8K by the final number), run the grader's controls and summarize the rest of the window.
# Needs fetch_inputs.sh to have run first.
#   scripts/grade_all.sh data/runs-2026-12-05b data/baseline-14b data
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
RUNS=$(cd "$1" && pwd); BASE=$(cd "$2" && pwd); mkdir -p "$3"; OUT=$(cd "$3" && pwd)
mkdir -p "$OUT/graded" "$OUT/controls"
W=$(mktemp -d); trap 'rm -rf "${W:?}"' EXIT
# grade.py names each run after its file, so link each reply file under a name that says which model it is
for k in bfcl gsm8k; do
  ln -s "$RUNS/q36.$k.jsonl" "$W/$k-qwen36-35b-a3b-2gpu.jsonl"
  ln -s "$BASE/$k.jsonl" "$W/$k-qwen14b-q4ks-1gpu.jsonl"
done
cd "$W"
python3 -I "$HERE/grade.py" bfcl "$HERE/bfcl_tasks.jsonl" "$HERE/data/possible_answer" bfcl-qwen14b-q4ks-1gpu.jsonl \
  bfcl-qwen36-35b-a3b-2gpu.jsonl --out "$OUT/graded/bfcl-summary.json" | tee "$OUT/graded/bfcl-summary.txt"
python3 -I "$HERE/grade.py" gsm8k "$HERE/gsm8k_tasks.jsonl" gsm8k-qwen14b-q4ks-1gpu.jsonl gsm8k-qwen36-35b-a3b-2gpu.jsonl \
  --out "$OUT/graded/gsm8k-summary.json" | tee "$OUT/graded/gsm8k-summary.txt"
cp ./*.graded.jsonl "$OUT/graded/"
python3 -I "$HERE/make_controls.py" "$HERE/bfcl_tasks.jsonl" "$HERE/data/possible_answer" "$W"
python3 -I "$HERE/grade.py" bfcl "$HERE/bfcl_tasks.jsonl" "$HERE/data/possible_answer" ctrl_gold.jsonl ctrl_wrong.jsonl ctrl_nocall.jsonl \
  --out "$OUT/controls/controls-summary.json" | tee "$OUT/controls/controls-summary.txt"
cp ctrl_*.jsonl "$OUT/controls/"
python3 -I "$HERE/summarize_two_cards.py" "$RUNS" "$BASE" "$OUT/summary.json" | tee "$OUT/summary.txt"
