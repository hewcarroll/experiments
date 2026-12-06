#!/bin/bash
# Follow-up to run_qwen36.sh: the 256k long-context length on its own (the main window's 45-minute guard skipped it).
# Pauses production, restores it on any exit.
set -u
HERE=$(cd "$(dirname "$0")" && pwd); R=$HERE/runs-2026-12-05b
OFF=$HOME/scratch-models-2026-12-05/bin/llama-b13002-vulkan/llama-b13002
Q36=$HOME/.lmstudio/models/lmstudio-community/Qwen3.6-35B-A3B-GGUF/Qwen3.6-35B-A3B-Q4_K_M.gguf
PORT=18080; URL=http://127.0.0.1:$PORT
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
export GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1
log() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$R/window.log"; }
SRV=""; SMI=""
restore() {
  [ -n "$SRV" ] && { kill "$SRV" 2>/dev/null; wait "$SRV" 2>/dev/null; sleep 3; }
  systemctl --user start llama-server.service
  for i in $(seq 1 300); do curl -sf http://127.0.0.1:1234/health >/dev/null 2>&1 && break; sleep 1; done
  log "production llama-server: $(systemctl --user is-active llama-server.service), health $(curl -s http://127.0.0.1:1234/health)"
  [ -n "$SMI" ] && kill "$SMI" 2>/dev/null
}
log "256k follow-up: stopping production llama-server"
systemctl --user stop llama-server.service
trap restore EXIT
sleep 3
nvidia-smi --query-gpu=timestamp,index,temperature.gpu,clocks.sm,power.draw,utilization.gpu,memory.used,clocks_throttle_reasons.active \
  --format=csv,noheader,nounits -l 1 >> "$R/gpu-256k.csv" 2>/dev/null &
SMI=$!
LD_LIBRARY_PATH=$OFF "$OFF/llama-server" -m "$Q36" -ngl 999 -fa on -sm layer -ts 16,12 -np 1 -t 8 -b 2048 -ub 512 --jinja \
  -cram 0 -c 262144 -ctk f16 -ctv f16 --host 127.0.0.1 --port $PORT > "$R/q36-256k.server.log" 2>&1 &
SRV=$!
for i in $(seq 1 900); do curl -sf $URL/health >/dev/null 2>&1 && break; kill -0 $SRV 2>/dev/null || { log "server died"; exit 1; }; sleep 1; done
log "q36: long-context 256000 (no time guard)"
python3 -I "$HERE/longctx.py" $URL "$HERE/wikitext-2-raw/wiki.train.raw" "$R/q36.longctx.jsonl" --targets 256000 --max-minutes 600 >> "$R/window.log" 2>&1
log "256k follow-up done"
