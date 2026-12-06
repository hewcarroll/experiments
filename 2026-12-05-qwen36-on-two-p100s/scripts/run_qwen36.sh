#!/bin/bash
# 2026-12-05 evening window on kala: Qwen3.6-35B-A3B Q4_K_M across BOTH P100s vs the production Qwen2.5-14B.
# Pauses production llama-server, restores it on any exit. Everything lands in runs-2026-12-05b/.
#   setsid nohup ./run_qwen36.sh > runs-2026-12-05b/all.out 2>&1 &
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
R=$HERE/runs-2026-12-05b; mkdir -p "$R"
OFF=$HOME/scratch-models-2026-12-05/bin/llama-b13002-vulkan/llama-b13002
LMS=$HOME/.lmstudio/extensions/backends/llama.cpp-linux-x86_64-vulkan-avx2-2.17.0
Q14=$HOME/.lmstudio/models/bartowski/Qwen2.5-14B-Instruct-GGUF/Qwen2.5-14B-Instruct-Q4_K_S.gguf
Q36=$HOME/.lmstudio/models/lmstudio-community/Qwen3.6-35B-A3B-GGUF/Qwen3.6-35B-A3B-Q4_K_M.gguf
HAY=$HERE/wikitext-2-raw/wiki.train.raw
PORT=18080; URL=http://127.0.0.1:$PORT
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
LONG_TARGETS=8000,31000,64000,128000,192000,256000

log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$R/window.log"; }
SRV=""; SMI=""
stop_server() { [ -n "$SRV" ] && { kill "$SRV" 2>/dev/null; wait "$SRV" 2>/dev/null; SRV=""; sleep 3; }; }
restore() {
  stop_server
  systemctl --user start llama-server.service
  for i in $(seq 1 300); do curl -sf http://127.0.0.1:1234/health >/dev/null 2>&1 && break; sleep 1; done
  log "production llama-server: $(systemctl --user is-active llama-server.service), health $(curl -s http://127.0.0.1:1234/health)"
  [ -n "$SMI" ] && kill "$SMI" 2>/dev/null
}
# start_server TAG BIN MODEL ARGS...  -> 0 when healthy, 1 when it died or never got healthy
start_server() {
  local tag=$1 bin=$2 model=$3; shift 3
  log "$tag: starting llama-server $*"
  LD_LIBRARY_PATH=$bin "$bin/llama-server" -m "$model" "$@" --host 127.0.0.1 --port $PORT > "$R/$tag.server.log" 2>&1 &
  SRV=$!
  for i in $(seq 1 900); do
    curl -sf $URL/health >/dev/null 2>&1 && break
    kill -0 $SRV 2>/dev/null || { log "$tag: server died: $(tail -3 "$R/$tag.server.log" | tr '\n' ' ' | cut -c1-300)"; SRV=""; return 1; }
    sleep 1
  done
  curl -sf $URL/health >/dev/null || { log "$tag: never healthy"; stop_server; return 1; }
  curl -sf $URL/props > "$R/$tag.props.json"
  log "$tag: ready; VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader | tr '\n' ' ')"
  return 0
}

log "window start; stopping production llama-server"
systemctl --user stop llama-server.service
trap restore EXIT
sleep 3
nvidia-smi --query-gpu=timestamp,index,temperature.gpu,clocks.sm,power.draw,utilization.gpu,memory.used,clocks_throttle_reasons.active \
  --format=csv,noheader,nounits -l 1 >> "$R/gpu.csv" 2>/dev/null &
SMI=$!
{ "$OFF/llama-server" --version 2>&1 | tail -2; "$LMS/llama-server" --version 2>&1 | tail -2; ls -l "$Q14" "$Q36"; } > "$R/config.txt" 2>&1

# 1. The production 14B, exactly as production runs it (LM Studio 2.17.0 build), on the lengths it can hold.
if start_server q14 "$LMS" "$Q14" --device Vulkan0 -ngl 999 --jinja -c 32768 --parallel 1 -t 8 -b 1024 -ub 512; then
  log "q14: long-context 8000,31000"
  python3 -I "$HERE/longctx.py" $URL "$HAY" "$R/q14.longctx.jsonl" --targets 8000,31000 >> "$R/window.log" 2>&1
  stop_server
fi

# 2-6. Qwen3.6-35B-A3B on both cards, upstream b13002 (int-dot path off: the P100 has no DP4A).
export GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1
log "q36: llama-bench pp512/tg128 x3, both cards (layer split 16/12)"
LD_LIBRARY_PATH=$OFF "$OFF/llama-bench" -m "$Q36" -ngl 99 -fa 1 -sm layer -ts 16/12 -p 512 -n 128 -r 3 -o json \
  > "$R/q36.bench.json" 2> "$R/q36.bench.stderr"
log "q36: bench exit $?"
log "q36: llama-bench again with -sm tensor (true tensor split; may not be supported on Vulkan)"
LD_LIBRARY_PATH=$OFF "$OFF/llama-bench" -m "$Q36" -ngl 99 -fa 1 -sm tensor -ts 16/12 -p 512 -n 128 -r 3 -o json \
  > "$R/q36.bench-tensor.json" 2> "$R/q36.bench-tensor.stderr"
log "q36: tensor-split bench exit $?"

COMMON=(-ngl 999 -fa on -sm layer -ts 16,12 -np 1 -t 8 -b 2048 -ub 512 --jinja -cram 0)
OK=""
for cfg in "f16 262144" "q8_0 262144" "q8_0 131072"; do
  set -- $cfg; kv=$1; ctx=$2
  if start_server "q36-$kv-$ctx" "$OFF" "$Q36" "${COMMON[@]}" -c "$ctx" -ctk "$kv" -ctv "$kv"; then OK="$kv $ctx"; break; fi
done
[ -z "$OK" ] && { log "q36: no configuration loaded; giving up"; exit 1; }
set -- $OK; KV=$1; CTX=$2
log "q36: running with KV $KV, context $CTX"
echo "$OK" > "$R/q36.config"

head -3 "$HERE/bfcl_tasks.jsonl" > "$R/smoke.jsonl"
python3 -I "$HERE/run_tasks.py" $URL "$R/smoke.jsonl" "$R/q36.smoke.jsonl" --max-tokens 512 >> "$R/window.log" 2>&1
python3 -I - "$R/q36.smoke.jsonl" >> "$R/window.log" 2>&1 <<'PYEOF'
import json, sys
for l in open(sys.argv[1]):
    r = json.loads(l); m = (r.get("response") or {}).get("choices", [{}])[0].get("message", {})
    print("smoke", r["id"], "error" if r.get("error") else "", json.dumps(m.get("tool_calls"))[:200], (m.get("content") or "")[:80])
PYEOF

# Long context first: it is the new question. Lengths over the loaded context are dropped.
T=$(python3 -c "print(','.join(t for t in '$LONG_TARGETS'.split(',') if int(t) + 600 <= $CTX))")
log "q36: long-context $T"
python3 -I "$HERE/longctx.py" $URL "$HAY" "$R/q36.longctx.jsonl" --targets "$T" --max-minutes 45 >> "$R/window.log" 2>&1

log "q36: speed prompts (8)"
python3 -I "$HERE/run_tasks.py" $URL "$HERE/speed_prompts.jsonl" "$R/q36.speed.jsonl" --max-tokens 512 >> "$R/window.log" 2>&1
log "q36: BFCL 400"
python3 -I "$HERE/run_tasks.py" $URL "$HERE/bfcl_tasks.jsonl" "$R/q36.bfcl.jsonl" --max-tokens 1024 >> "$R/window.log" 2>&1
log "q36: GSM8K 100"
python3 -I "$HERE/run_tasks.py" $URL "$HERE/gsm8k_tasks.jsonl" "$R/q36.gsm8k.jsonl" --max-tokens 1024 >> "$R/window.log" 2>&1
stop_server
log "window done"
