#!/bin/bash
# The full 2026-12-05 test window on kala: pause production, run every configuration, restart production.
#   run_all.sh [STEP ...]   (default: all steps in order)
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
M=$HOME/models/eval-2026-12-05
OFF=$HOME/scratch-models-2026-12-05/bin/llama-b13002-vulkan/llama-b13002
PRISM=$HOME/scratch-models-2026-12-05/bin/llama-prism-b12220-vulkan/llama-prism-b12220-41c86f7
LMS=$HOME/.lmstudio/extensions/backends/llama.cpp-linux-x86_64-vulkan-avx2-2.17.0
Q14=$HOME/.lmstudio/models/bartowski/Qwen2.5-14B-Instruct-GGUF/Qwen2.5-14B-Instruct-Q4_K_S.gguf
BON_Q2=$M/Ternary-Bonsai-2.5-27B-Q2_0.gguf
BON_PQ2=$M/Ternary-Bonsai-2.5-27B-PQ2_0-mtp.gguf
BON_PTQ1=$M/Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf
SAL=$M/Underdog-Saluki-27B-1.0-IQ2-mix.gguf
MTP3=(--spec-type draft-mtp --spec-draft-n-max 3 --spec-draft-p-min 0.1)
MTP1=(--spec-type draft-mtp --spec-draft-n-max 1 --spec-draft-p-min 0.6)

restore() {
  systemctl --user start llama-server.service
  for i in $(seq 1 120); do curl -sf http://127.0.0.1:1234/health >/dev/null 2>&1 && break; sleep 1; done
  echo "[$(date +%H:%M:%S)] production llama-server: $(systemctl --user is-active llama-server.service), health $(curl -s http://127.0.0.1:1234/health)" | tee -a "$HERE/runs/window.log"
}
mkdir -p "$HERE/runs"
echo "[$(date +%H:%M:%S)] stopping production llama-server" | tee -a "$HERE/runs/window.log"
systemctl --user stop llama-server.service
trap restore EXIT
sleep 3

STEPS=("$@")
[ ${#STEPS[@]} -eq 0 ] && STEPS=(bonsai saluki qwen14b prism-pq2 prism-ptq1)
for s in "${STEPS[@]}"; do
  case $s in
    bonsai)     "$HERE/run_config.sh" bonsai-q2_0-b13002  "$OFF" "$BON_Q2" bench,intdot,ppl,speed,bfcl,gsm8k ;;
    saluki)     "$HERE/run_config.sh" saluki-iq2mix-b13002 "$OFF" "$SAL"   bench,intdot,ppl,speed,bfcl,gsm8k ;;
    qwen14b)    "$HERE/run_config.sh" qwen14b-q4ks-b13002   "$OFF" "$Q14"  bench   # LM Studio ships no llama-bench
                "$HERE/run_config.sh" qwen14b-q4ks-lmstudio "$LMS" "$Q14"  speed,bfcl,gsm8k ;;
    prism-pq2)  "$HERE/run_config.sh" bonsai-pq2_0-prism        "$PRISM" "$BON_PQ2" bench,ppl,speed
                "$HERE/run_config.sh" bonsai-pq2_0-prism-mtp3   "$PRISM" "$BON_PQ2" speed "${MTP3[@]}"
                "$HERE/run_config.sh" bonsai-pq2_0-prism-mtp1   "$PRISM" "$BON_PQ2" speed "${MTP1[@]}" ;;
    prism-ptq1) "$HERE/run_config.sh" bonsai-ptq1_0-prism       "$PRISM" "$BON_PTQ1" bench,speed
                "$HERE/run_config.sh" bonsai-ptq1_0-prism-mtp3  "$PRISM" "$BON_PTQ1" speed "${MTP3[@]}" ;;
    smoke)      "$HERE/run_config.sh" smoke-bonsai "$OFF" "$BON_Q2" speed ;;
    *) echo "unknown step $s" ;;
  esac
done
