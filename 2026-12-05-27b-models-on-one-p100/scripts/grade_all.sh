#!/bin/bash
# Grade every run (BFCL with Berkeley's unmodified AST checker, GSM8K by the final number), run the grader's own
# controls and summarize speed, perplexity and telemetry. Needs fetch_inputs.sh to have run first.
#   scripts/grade_all.sh RUNS_DIR OUT_DIR TAG [TAG ...]       (TAG = a run folder name in RUNS_DIR)
# Writes OUT_DIR/graded/ (per-item verdicts and summaries), OUT_DIR/controls/ and OUT_DIR/summary.json.
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
RUNS=$(cd "$1" && pwd); mkdir -p "$2"; OUT=$(cd "$2" && pwd); shift 2
mkdir -p "$OUT/graded" "$OUT/controls"
W=$(mktemp -d); trap 'rm -rf "${W:?}"' EXIT
# grade.py names each run after its file, and every run's files are called bfcl.jsonl and gsm8k.jsonl, so link them
# under unique names first; the per-item verdicts it writes next to each link are then copied out.
for t in "$@"; do for k in bfcl gsm8k; do [ -f "$RUNS/$t/$k.jsonl" ] && ln -s "$RUNS/$t/$k.jsonl" "$W/$k-$t.jsonl"; done; done
cd "$W"
python3 -I "$HERE/grade.py" bfcl "$HERE/bfcl_tasks.jsonl" "$HERE/data/possible_answer" $(ls bfcl-*.jsonl) \
  --out "$OUT/graded/bfcl-summary.json" | tee "$OUT/graded/bfcl-summary.txt"
python3 -I "$HERE/grade.py" gsm8k "$HERE/gsm8k_tasks.jsonl" $(ls gsm8k-*.jsonl) \
  --out "$OUT/graded/gsm8k-summary.json" | tee "$OUT/graded/gsm8k-summary.txt"
cp ./*.graded.jsonl "$OUT/graded/"
# Controls: replies built from the answer key must all pass, replies with one argument corrupted must all fail,
# and empty replies may pass only the irrelevance tasks.
python3 -I "$HERE/make_controls.py" "$HERE/bfcl_tasks.jsonl" "$HERE/data/possible_answer" "$W"
python3 -I "$HERE/grade.py" bfcl "$HERE/bfcl_tasks.jsonl" "$HERE/data/possible_answer" ctrl_gold.jsonl ctrl_wrong.jsonl ctrl_nocall.jsonl \
  --out "$OUT/controls/controls-summary.json" | tee "$OUT/controls/controls-summary.txt"
cp ctrl_*.jsonl "$OUT/controls/"
python3 -I "$HERE/summarize.py" "$RUNS" "$OUT/summary.json" | tee "$OUT/summary.txt"
