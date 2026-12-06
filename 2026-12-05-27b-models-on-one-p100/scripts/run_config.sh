#!/bin/bash
# Runs one model configuration on kala's Tesla P100 (Vulkan) and saves everything under runs/<tag>/.
#   run_config.sh TAG BIN_DIR MODEL STAGES [extra llama-server args...]
# STAGES is a comma list of: bench, intdot, bfcl, gsm8k, speed, ppl
# GPU telemetry is logged once a second for the whole call.
# The caller stops the production llama-server first (see run_all.sh).
set -u
TAG=$1; BIN=$2; MODEL=$3; STAGES=$4; shift 4; EXTRA=("$@")
HERE=$(cd "$(dirname "$0")" && pwd)
OUT=$HERE/runs/$TAG; mkdir -p "$OUT"
PORT=18080; URL=http://127.0.0.1:$PORT
export LD_LIBRARY_PATH=$BIN
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
# Every build except LM Studio's 2.17.0 takes llama.cpp's slow int8 path on the P100
# (no DP4A, but the driver reports int dot as accelerated), so turn it off for them.
case "$BIN" in *lmstudio*) ;; *) export GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1 ;; esac

log() { echo "[$(date +%H:%M:%S)] $TAG: $*" | tee -a "$OUT/run.log"; }
has() { [[ ",$STAGES," == *",$1,"* ]]; }

nvidia-smi --query-gpu=timestamp,temperature.gpu,clocks.sm,power.draw,utilization.gpu,memory.used,clocks_throttle_reasons.active \
  --format=csv,noheader,nounits -l 1 >> "$OUT/gpu.csv" 2>/dev/null &
SMI=$!
SRV=""
cleanup() {
  [ -n "$SRV" ] && kill "$SRV" 2>/dev/null && wait "$SRV" 2>/dev/null
  kill "$SMI" 2>/dev/null; wait "$SMI" 2>/dev/null
}
trap cleanup EXIT

{
  echo "tag=$TAG"; echo "bin=$BIN"; echo "model=$MODEL"; echo "extra=${EXTRA[*]}"
  echo "int_dot_disabled=${GGML_VK_DISABLE_INTEGER_DOT_PRODUCT:-0}"
  "$BIN/llama-server" --version 2>&1 | tail -2
  ls -l "$MODEL"   # SHA-256 was checked at download (fetch.log); hashing 8 GB off the HDD here took 2 min
  nvidia-smi --query-gpu=name,driver_version,vbios_version,power.limit --format=csv,noheader
} > "$OUT/config.txt" 2>&1

if has bench; then
  log "llama-bench pp512/tg128, 5 reps"
  "$BIN/llama-bench" -m "$MODEL" -ngl 99 -fa 1 -p 512 -n 128 -r 5 -o json \
     > "$OUT/bench.json" 2> "$OUT/bench.stderr"
  log "bench exit $?"
fi

if has intdot; then
  log "llama-bench pp512/tg128, 3 reps, with the int8 dot-product path LEFT ON"
  env -u GGML_VK_DISABLE_INTEGER_DOT_PRODUCT "$BIN/llama-bench" -m "$MODEL" -ngl 99 -fa 1 -p 512 -n 128 -r 3 -o json \
     > "$OUT/bench-intdot-on.json" 2> "$OUT/bench-intdot-on.stderr"
  log "intdot bench exit $?"
fi

if has ppl; then
  log "perplexity, wikitext-2 test, 40 chunks of 512"
  "$BIN/llama-perplexity" -m "$MODEL" -ngl 99 -fa on -c 512 --chunks 40 -f "$HERE/wikitext-2-raw/wiki.test.raw" \
     > "$OUT/ppl.stdout" 2> "$OUT/ppl.stderr"
  log "ppl exit $?: $(grep -o 'Final estimate: PPL = [0-9.]* +/- [0-9.]*' "$OUT/ppl.stderr" "$OUT/ppl.stdout" | tail -1)"
fi

if has bfcl || has gsm8k || has speed; then
  log "starting llama-server ${EXTRA[*]}"
  "$BIN/llama-server" -m "$MODEL" --device Vulkan0 -ngl 999 -fa on -c 16384 -np 1 -t 8 -b 1024 -ub 512 \
     --jinja --host 127.0.0.1 --port $PORT "${EXTRA[@]}" > "$OUT/server.log" 2>&1 &
  SRV=$!
  for i in $(seq 1 300); do
    curl -sf $URL/health >/dev/null 2>&1 && break
    kill -0 $SRV 2>/dev/null || { log "server died"; exit 1; }
    sleep 1
  done
  curl -sf $URL/health >/dev/null || { log "server never became healthy"; exit 1; }
  curl -sf $URL/props > "$OUT/props.json"
  log "server ready"
  if has speed; then
    log "speed prompts (8, max 512 tokens, thinking off, temperature 0)"
    python3 "$HERE/run_tasks.py" $URL "$HERE/speed_prompts.jsonl" "$OUT/speed.jsonl" --max-tokens 512 >> "$OUT/run.log" 2>&1
  fi
  if has bfcl; then
    log "BFCL v4 sample (400, thinking off, temperature 0)"
    python3 "$HERE/run_tasks.py" $URL "$HERE/bfcl_tasks.jsonl" "$OUT/bfcl.jsonl" --max-tokens 1024 >> "$OUT/run.log" 2>&1
  fi
  if has gsm8k; then
    log "GSM8K sample (150, thinking off, temperature 0)"
    python3 "$HERE/run_tasks.py" $URL "$HERE/gsm8k_tasks.jsonl" "$OUT/gsm8k.jsonl" --max-tokens 1024 >> "$OUT/run.log" 2>&1
  fi
  kill $SRV; wait $SRV 2>/dev/null; SRV=""
  log "server stopped"
fi
log "done"
