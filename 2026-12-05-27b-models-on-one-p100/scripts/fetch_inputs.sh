#!/bin/bash
# Download the third-party test inputs at the versions this experiment used, rebuild the task files from them and
# check every file against the SHA-256 recorded in inputs.sha256. Run it from anywhere; everything lands next to
# this script, which is where run_config.sh and grade.py look for it. Nothing here is republished in this folder.
#   scripts/fetch_inputs.sh
set -euo pipefail
cd "$(dirname "$0")"
C=$(cat bfcl_shim/GORILLA_COMMIT)
R=https://raw.githubusercontent.com/ShishirPatil/gorilla/$C/berkeley-function-call-leaderboard/bfcl_eval
mkdir -p data/possible_answer bfcl_data gsm8k
# BFCL v4 (Apache-2.0): the question files, the answer key and the two checker files grade.py imports unchanged
for c in simple_python multiple parallel parallel_multiple irrelevance; do
  curl -sSfL -o "bfcl_data/BFCL_v4_$c.json" "$R/data/BFCL_v4_$c.json"
  [ "$c" = irrelevance ] || curl -sSfL -o "data/possible_answer/BFCL_v4_$c.json" "$R/data/possible_answer/BFCL_v4_$c.json"
done
curl -sSfL -o bfcl_shim/bfcl_eval/eval_checker/ast_eval/ast_checker.py "$R/eval_checker/ast_eval/ast_checker.py"
curl -sSfL -o bfcl_shim/bfcl_eval/constants/type_mappings.py "$R/constants/type_mappings.py"
# GSM8K test set (MIT) and WikiText-2 raw (CC BY-SA), the copy llama.cpp's own CI uses
curl -sSfL -o gsm8k/test.jsonl https://raw.githubusercontent.com/openai/grade-school-math/master/grade_school_math/data/test.jsonl
curl -sSfL -o wikitext-2-raw-v1.zip https://huggingface.co/datasets/ggml-org/ci/resolve/main/wikitext-2-raw-v1.zip
python3 -I -c "import zipfile; zipfile.ZipFile('wikitext-2-raw-v1.zip').extractall('.')"
# The task files the runs used: 80 per BFCL category and 100 GSM8K problems, both drawn with seed 20261205
python3 -I prepare_bfcl.py bfcl_data bfcl_tasks.jsonl --per-category 80 --seed 20261205
python3 -I prepare_gsm8k.py gsm8k/test.jsonl gsm8k_tasks.jsonl --n 100 --seed 20261205
sha256sum -c inputs.sha256
